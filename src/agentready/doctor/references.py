"""Static reference checker for agent-facing guidance (stdlib only, offline, deterministic).

Scope: AGENTS.md, CLAUDE.md, README.md, docs/ARCHITECTURE.md, docs/START_HERE.md,
docs/agent/**/*.md, docs/infrastructure/**/*.md (Hybrid projects keep the CloudFormation standards
there) and .agents/skills/*/SKILL.md. Decision records (docs/adr/**, docs/infrastructure/adr/**)
and work records (docs/work/**) are never scanned because history may legitimately cite removed
structures.

Extracted references (fenced code blocks are skipped for paths and links):

* Relative markdown links ``[text](target)`` resolved against the containing file
  (``missing-link``); URLs, ``mailto:``, anchor-only, absolute and placeholder targets are ignored.
* ``@path`` import lines in CLAUDE.md (``missing-link``).
* Backticked tokens made only of path characters that contain ``/`` and whose first segment is an
  existing top-level entry or one of a small known set (``missing-path``).  Placeholders
  (``<env>``, ``{x}``), globs, ``...``, URLs and tokens under runtime-created locations
  (``docs/work/``, ``.tools/``, ...) are ignored.  A ``:line`` suffix and trailing punctuation or
  ``/`` are stripped.
* ``python scripts/project.py <cmd> [--flag]`` citations.  Accepted subcommands are read
  statically (``ast``, no execution) from the target project's scripts/project.py; when it is
  missing or unparsable command checks are skipped (``unknown-command``).  Flags are checked
  only for the few commands in ``COMMAND_OPTIONS`` (``unknown-option``).
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

KNOWN_ROOTS = (
    "docs",
    "scripts",
    "stacks",
    "policies",
    "tests",
    "src",
    ".agents",
    ".claude",
    "deployment",
    "parameters",
    "templates",
    "infrastructure",
    ".githooks",
    ".github",
)
RUNTIME_PREFIXES = (
    "docs/work/",
    "docs/adr/",
    "docs/verification/",
    ".tools/",
    ".venv/",
    ".git/",
    ".agentready/",
    "dist/",
    "build/",
    "node_modules/",
)
RUNTIME_FILES = (
    "docs/agent/hooks.json",
    "docs/infrastructure/hooks.json",
    ".identifier-denylist",
    ".identifier-allowlist",
)
# Flags accepted by every generated project.py (python and cloudformation) for these commands.
COMMAND_OPTIONS = {
    "context": {"--format"},
    "status": {"--format"},
    "check": {"--work"},
    "verify": {"--work"},
}
_COMMON_FLAGS = {"--help", "-h"}

_FENCE = re.compile(r"^\s*(```|~~~)")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"!?\[[^\]\n]*\]\(\s*(<[^>\n]*>|[^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_PATH_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)*/?$")
_COMMAND = re.compile(r"python3?\s+scripts/project\.py(?:[ \t]+([^`\n]*))?")
_WORD = re.compile(r"^[a-z][a-z0-9-]*$")


# CI-provider assets exist only for the provider chosen at init (`agentready init --ci`), which
# is recorded in `.agentready/manifest.toml` as `[initialization] ci`. This module is also copied
# into generated projects, so it stays stdlib-only; tests keep these sets in sync with
# `agentready.render.ci_provider.excluded_files`.
BITBUCKET_CI_PATHS = frozenset(
    {
        "bitbucket-pipelines.yml",
        "deployment/bitbucket-pipelines.yml.example",
        "infrastructure/deployment/bitbucket-pipelines.yml.example",  # Hybrid layout
        "docs/infrastructure/OIDC_BITBUCKET.md",
    }
)
GITHUB_CI_PATHS = frozenset({".github/workflows/ci.yml"})
CI_CHOICES = ("bitbucket", "github", "none")


def read_manifest(root: Path) -> dict[str, object] | None:
    """Parse `.agentready/manifest.toml`; None when absent (e.g. detached), unsafe or invalid."""

    path = Path(root) / ".agentready" / "manifest.toml"
    try:
        if path.is_symlink() or not path.is_file():
            return None
        parsed = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return None
    return parsed


def ci_optional_paths(manifest: dict[str, object] | None) -> frozenset[str]:
    """Project-relative CI-provider files that may legitimately be absent.

    Keyed on the provider recorded at init:

    * ``bitbucket``: the GitHub workflow is optional (never in Hybrid, where it is Python CI);
    * ``github``: the Bitbucket files are optional;
    * ``none``: every provider file is optional (the Hybrid Python workflow excepted).

    Fallbacks when the choice is unknown: no manifest (detached project) or an
    infrastructure manifest without ``[initialization] ci`` (older project) exempts all provider
    files, the lenient behaviour from before provider awareness; a valid manifest of a pure Python
    project exempts nothing, because it never renders provider files.
    """

    everything = BITBUCKET_CI_PATHS | GITHUB_CI_PATHS
    if manifest is None:
        return everything
    components = manifest.get("components")
    hybrid = isinstance(components, list) and "cloudformation" in components
    if manifest.get("family", "python") != "cloudformation" and not hybrid:
        return frozenset()
    github = frozenset() if hybrid else GITHUB_CI_PATHS
    initialization = manifest.get("initialization")
    ci = initialization.get("ci") if isinstance(initialization, dict) else None
    if ci == "bitbucket":
        return github
    if ci == "github":
        return BITBUCKET_CI_PATHS
    if ci == "none":
        return BITBUCKET_CI_PATHS | github
    return BITBUCKET_CI_PATHS | github if hybrid else everything


@dataclass(frozen=True, slots=True, order=True)
class Problem:
    file: str
    line: int
    kind: str
    target: str


def default_files(root: Path) -> list[Path]:
    """Return the scoped guidance files that exist (sorted, symlinks excluded)."""

    candidates = [
        root / "AGENTS.md",
        root / "CLAUDE.md",
        root / "README.md",
        root / "docs" / "ARCHITECTURE.md",
        root / "docs" / "START_HERE.md",
    ]
    agent_docs = root / "docs" / "agent"
    if agent_docs.is_dir() and not agent_docs.is_symlink():
        candidates.extend(sorted(agent_docs.rglob("*.md")))
    infrastructure_docs = root / "docs" / "infrastructure"
    if infrastructure_docs.is_dir() and not infrastructure_docs.is_symlink():
        for doc in sorted(infrastructure_docs.rglob("*.md")):
            parts = doc.relative_to(infrastructure_docs).parts
            if parts[0] not in ("adr", "work"):
                candidates.append(doc)
    skills = root / ".agents" / "skills"
    if skills.is_dir() and not skills.is_symlink():
        candidates.extend(sorted(skills.glob("*/SKILL.md")))
    return [p for p in candidates if p.is_file() and not p.is_symlink()]


def accepted_commands(root: Path) -> set[str] | None:
    """Statically read subcommands from scripts/project.py; None when unavailable."""

    path = root / "scripts" / "project.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError, ValueError):
        return None
    constants: dict[str, list[str]] = {}

    def strings(node: ast.AST) -> list[str]:
        if not isinstance(node, (ast.Tuple, ast.List)):
            return []
        values: list[str] = []
        for item in node.elts:
            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                values.append(item.value)
            elif isinstance(item, ast.Starred) and isinstance(item.value, ast.Name):
                values.extend(constants.get(item.value.id, []))
        return values

    commands: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in ("COMMANDS", "FORWARDED"):
                constants[target.id] = strings(node.value)
                commands.update(constants[target.id])
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        first = node.args[0] if node.args else None
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue
        if node.func.attr == "add_parser":
            commands.add(first.value)
        elif node.func.attr == "add_argument" and first.value == "command":
            for keyword in node.keywords:
                if keyword.arg == "choices":
                    commands.update(strings(keyword.value))
    return commands or None


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(root.resolve())
    except (ValueError, OSError):
        return False
    return True


def _path_target(token: str, root: Path, top_level: set[str]) -> str | None:
    """Normalise a backticked token into a checkable root-relative path, or None to skip."""

    token = token.strip().rstrip(".,;:)")
    token = re.sub(r":\d+(?:-\d+)?$", "", token)
    if token.startswith("./"):
        token = token[2:]
    if "/" not in token or not _PATH_TOKEN.match(token) or "..." in token:
        return None
    rel = token.rstrip("/")
    segments = rel.split("/")
    if ".." in segments or "" in segments or "." in segments:
        return None
    if segments[0] not in top_level and segments[0] not in KNOWN_ROOTS:
        return None
    if rel.startswith(RUNTIME_PREFIXES) or rel + "/" in RUNTIME_PREFIXES or rel in RUNTIME_FILES:
        return None
    return rel


def _link_target(raw: str) -> str | None:
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    target = target.split("#", 1)[0].split("?", 1)[0]
    if not target or target.startswith(("/", "#", "~")) or _SCHEME.match(target):
        return None
    if any(ch in target for ch in "<>{}*$|\\") or "..." in target:
        return None
    return unquote(target)


def _command_problems(arguments: str, accepted: set[str] | None) -> list[tuple[str, str]]:
    cut = re.split(r"`|&&|\||;|>", arguments)[0]
    tokens = cut.split()
    if not tokens:
        return []
    found: list[tuple[str, str]] = []
    command = tokens[0].rstrip(".,;:)")
    if not _WORD.match(command):
        return []
    if accepted is not None and command not in accepted:
        return [("unknown-command", command)]
    allowed = COMMAND_OPTIONS.get(command)
    if allowed is None:
        return []
    for token in tokens[1:]:
        flag = token.strip("[]()`.,;:").split("=", 1)[0]
        if re.fullmatch(r"--[a-z][a-z0-9-]*", flag) and flag not in allowed | _COMMON_FLAGS:
            found.append(("unknown-option", f"{command} {flag}"))
    return found


def find_reference_problems(root: Path, files: Iterable[Path] | None = None) -> list[Problem]:
    """Return sorted reference problems for ``files`` (default: the guidance scope)."""

    root = Path(root)
    scoped = list(files) if files is not None else default_files(root)
    try:
        top_level = {entry.name for entry in root.iterdir()}
    except OSError:
        top_level = set()
    accepted = accepted_commands(root)
    optional_ci = ci_optional_paths(read_manifest(root))
    problems: set[Problem] = set()
    # Hybrid projects keep infrastructure under infrastructure/; their infrastructure docs
    # cite catalog paths (stacks/, deployment/, tests/...) relative to that directory.
    infrastructure = root / "infrastructure"
    hybrid = infrastructure.is_dir() and not infrastructure.is_symlink()
    for file in scoped:
        path = file if file.is_absolute() else root / file
        try:
            text = path.read_text(encoding="utf-8")
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except (OSError, UnicodeError, ValueError):
            continue
        bases = [root]
        if hybrid and rel.startswith("docs/infrastructure/"):
            bases.append(infrastructure)
        in_fence = False
        for number, line in enumerate(text.splitlines(), start=1):
            if _FENCE.match(line):
                in_fence = not in_fence
                continue
            for match in _COMMAND.finditer(line):
                for kind, target in _command_problems(match.group(1) or "", accepted):
                    problems.add(Problem(rel, number, kind, target))
            if in_fence:
                continue
            if path.name == "CLAUDE.md":
                imported = re.match(r"^@(\S+)\s*$", line)
                if imported is not None:
                    imp = _link_target(imported.group(1))
                    if imp is not None and not (path.parent / imp).exists():
                        problems.add(Problem(rel, number, "missing-link", imp))
            for span in _CODE_SPAN.finditer(line):
                rel_path = _path_target(span.group(1), root, top_level)
                if (
                    rel_path is not None
                    and rel_path not in optional_ci
                    and not any(
                        _inside(root, base / rel_path) and (base / rel_path).exists()
                        for base in bases
                    )
                ):
                    problems.add(Problem(rel, number, "missing-path", rel_path))
            for link in _LINK.finditer(_CODE_SPAN.sub(" ", line)):
                href = _link_target(link.group(1))
                if href is None:
                    continue
                resolved = path.parent / href
                if _inside(root, resolved) and not resolved.exists():
                    try:
                        target_rel = resolved.resolve().relative_to(root.resolve()).as_posix()
                    except (ValueError, OSError):
                        target_rel = ""
                    if target_rel in optional_ci:
                        continue
                if not (_inside(root, resolved) and resolved.exists()):
                    problems.add(Problem(rel, number, "missing-link", href))
    return sorted(problems)


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    """Print ``file:line: kind: target`` per problem; exit 1 if any."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        print("usage: reference_check.py (no arguments)", file=sys.stderr)
        return 2
    base = root if root is not None else Path(__file__).resolve().parents[1]
    problems = find_reference_problems(base)
    for problem in problems:
        print(f"{problem.file}:{problem.line}: {problem.kind}: {problem.target}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
