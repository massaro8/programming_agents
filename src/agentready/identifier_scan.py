"""Sensitive identifier scanner for repository files (stdlib only, offline).

Reports ``file:line: kind`` and NEVER the matched value.  Kinds: aws-account-id,
aws-access-key, secret-key-assignment, bitbucket-uuid, user-home-path, private-key and
deny-list.  Files come from ``git ls-files`` (tracked plus untracked-not-ignored) when the root
is inside a git work tree, otherwise from a tree walk.  Documented example values and the exact
values listed in the tracked ``.identifier-allowlist`` are ignored.  Terms in the optional
untracked ``.identifier-denylist`` (one per line, ``#`` comments) are matched case-insensitively.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ALLOWLIST_FILE = ".identifier-allowlist"
DENYLIST_FILE = ".identifier-denylist"
SKIP_DIRS = {".git", ".tools", ".venv", "node_modules", "__pycache__"}
MAX_BYTES = 1_000_000
EXAMPLE_ACCOUNTS = {
    "123456789012",
    "111122223333",
    "444455556666",
    "000000000000",
    "210987654321",
    "999999999999",
}
PLACEHOLDER_USERS = {
    "user",
    "username",
    "you",
    "me",
    "name",
    "yourname",
    "your-name",
    "runner",
    "default",
    "public",
    "shared",
    "example",
    "ubuntu",
    "app",
    "node",
    "vscode",
    "circleci",
    "build",
    "builder",
    "dev",
    "developer",
    "home",
    "test",
}
_ACCOUNT_PATTERNS = (
    re.compile(r":iam::(\d{12}):"),
    re.compile(r"arn:[a-z0-9-]*:[a-z0-9-]*:[a-z0-9-]*:(\d{12}):"),
    re.compile(r"(?i)\baccount(?:[_\s-]?id)?\b[^\n\d]{0,12}?(?<!\d)(\d{12})(?!\d)"),
)
_KEY = re.compile(r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b")
_SECRET = re.compile(
    r"(?i)aws_secret_access_key[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"
)
_UUID = re.compile(
    r"(\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\})"
)
_HOME = (
    re.compile(r"[A-Za-z]:[\\/]Users[\\/]([A-Za-z0-9._-]+)"),
    re.compile(r"(?<![A-Za-z0-9._~-])/home/([A-Za-z0-9._-]+)"),
    re.compile(r"(?<![A-Za-z0-9._~-])/Users/([A-Za-z0-9._-]+)"),
)
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")


@dataclass(frozen=True, slots=True, order=True)
class Finding:
    file: str
    line: int
    kind: str


def _terms(root: Path, name: str) -> list[str]:
    try:
        lines = (root / name).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return []
    return [s for line in lines if (s := line.strip()) and not s.startswith("#")]


def _is_example_secret(value: str) -> bool:
    return value.upper().endswith("EXAMPLEKEY") or value.upper().endswith("EXAMPLE")


def scan_text(
    text: str, rel: str, allow: frozenset[str] = frozenset(), deny: tuple[str, ...] = ()
) -> list[Finding]:
    found: set[Finding] = set()
    lowered_deny = tuple(term.lower() for term in deny)
    for number, line in enumerate(text.splitlines(), start=1):

        def add(kind: str, value: str | None = None, number: int = number) -> None:
            if value is None or value not in allow:
                found.add(Finding(rel, number, kind))

        for pattern in _ACCOUNT_PATTERNS:
            for match in pattern.finditer(line):
                value = match.group(1)
                if value not in EXAMPLE_ACCOUNTS and len(set(value)) > 1:
                    add("aws-account-id", value)
        for match in _KEY.finditer(line):
            if not match.group(1).endswith("EXAMPLE"):
                add("aws-access-key", match.group(1))
        for match in _SECRET.finditer(line):
            if not _is_example_secret(match.group(1)):
                add("secret-key-assignment", match.group(1))
        for match in _UUID.finditer(line):
            if len(set(match.group(1)[1:-1].replace("-", "").lower())) > 1:
                add("bitbucket-uuid", match.group(1))
        for pattern in _HOME:
            for match in pattern.finditer(line):
                if match.group(1).lower() not in PLACEHOLDER_USERS:
                    add("user-home-path", match.group(1))
        if _PRIVATE_KEY.search(line):
            add("private-key")
        lowered = line.lower()
        if any(term in lowered for term in lowered_deny):
            add("deny-list")
    return sorted(found)


def _git_files(root: Path) -> list[str] | None:
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode:
        return None
    return sorted({p for p in result.stdout.decode("utf-8", "replace").split("\0") if p})


def _walk_files(root: Path) -> list[str]:
    files: list[str] = []
    for directory, children, names in os.walk(root, followlinks=False):
        children[:] = sorted(c for c in children if c not in SKIP_DIRS)
        for name in sorted(names):
            files.append((Path(directory) / name).relative_to(root).as_posix())
    return files


def scan_project(root: Path, *, use_git: bool = True) -> list[Finding]:
    root = Path(root)
    names = _git_files(root) if use_git else None
    if names is None:
        names = _walk_files(root)
    allow = frozenset(_terms(root, ALLOWLIST_FILE))
    deny = tuple(_terms(root, DENYLIST_FILE))
    findings: list[Finding] = []
    for rel in names:
        if rel in (ALLOWLIST_FILE, DENYLIST_FILE) or set(rel.split("/")) & SKIP_DIRS:
            continue
        path = root / rel
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        findings.extend(scan_text(data.decode("utf-8", "replace"), rel, allow, deny))
    return sorted(findings)


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    """Print ``file:line: kind`` per finding (never the value); exit 1 if any."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    base = root if root is not None else Path(__file__).resolve().parents[1]
    if arguments[:1] == ["--root"] and len(arguments) == 2:
        base = Path(arguments[0 + 1])
    elif arguments:
        print("usage: identifier_scan.py [--root PATH]", file=sys.stderr)
        return 2
    findings = scan_project(base)
    for finding in findings:
        print(f"{finding.file}:{finding.line}: {finding.kind}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
