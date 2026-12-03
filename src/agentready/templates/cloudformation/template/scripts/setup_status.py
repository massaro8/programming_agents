"""Offline setup status of a generated CloudFormation project.

Usage: python scripts/setup_status.py [--format text|json] [--aws ENV]

Shows what is generated, configured, locally validated, externally verified, pending, not
applicable or failed, and the next action. It reads files only and writes nothing. External facts
(AWS identities, CI variables, OIDC login, first deployment) are never inferred from files; only
`--aws ENV` runs the read-only `bash scripts/bootstrap.sh status ENV` with the operator's own
credentials. No secret or account identifier is printed (12-digit numbers are masked).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
STATES = (
    "GENERATED",
    "CONFIGURED",
    "LOCALLY_VALIDATED",
    "EXTERNALLY_VERIFIED",
    "PENDING",
    "NOT_APPLICABLE",
    "FAILED",
)
LEGEND = (
    "GENERATED=file exists; CONFIGURED=values set; LOCALLY_VALIDATED=offline check passed; "
    "EXTERNALLY_VERIFIED=confirmed in AWS; PENDING=to do; NOT_APPLICABLE=not needed; "
    "FAILED=fix first"
)
PLACEHOLDER = "REPLACE_WITH_WORKSPACE"
RECEIPT = ".validation/deploy-receipt.sha256"
RECEIPT_LINE = re.compile(r"([0-9a-f]{64}) [ *]([A-Za-z0-9_./-]+)")
ENV_NAME = re.compile(r"[a-z][a-z0-9-]*")
CHECK = "python scripts/project.py check"
Item = dict[str, str]


def item(state: str, name: str, evidence: str, action: str = "") -> Item:
    return {"state": state, "item": name, "evidence": evidence, "next": action}


def mask(text: str) -> str:
    return re.sub(r"\b\d{12}\b", "<account>", text)


def base(root: Path) -> tuple[Path, str]:
    return (
        (root / "infrastructure", "infrastructure/")
        if (root / "infrastructure").is_dir()
        else (root, "")
    )


def read_rows(path: Path) -> list[list[str]]:
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            rows.append(line.split())
    return rows


def ci_provider(root: Path) -> str:
    manifest = root / ".agentready/manifest.toml"
    try:
        value = tomllib.loads(manifest.read_text(encoding="utf-8"))["initialization"]["ci"]
        if value in ("bitbucket", "github", "none"):
            return str(value)
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        pass
    if (root / "bitbucket-pipelines.yml").is_file():
        return "bitbucket"
    if (root / ".github/workflows/ci.yml").is_file() and not (root / "infrastructure").is_dir():
        return "github"
    return "none"


def environments(root: Path) -> list[tuple[str, str]] | str:
    """(name, region) pairs from environments.conf, or an error message."""
    path = base(root)[0] / "deployment/environments.conf"
    try:
        rows = read_rows(path)
    except OSError:
        return "deployment/environments.conf is missing"
    result = []
    for row in rows:
        if len(row) != 7 or not ENV_NAME.fullmatch(row[1]):
            return "a row of deployment/environments.conf is invalid (seven fields required)"
        result.append((row[1], row[3]))
    return result


def tools_item(root: Path) -> Item:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from infrastructure_tools import find_tool

        found = {name: find_tool(root, name) for name in ("cfn-lint", "cfn-guard")}
    except ImportError:
        found = {name: shutil.which(name) for name in ("cfn-lint", "cfn-guard")}
    missing = [name for name, where in found.items() if not where]
    if not missing:
        return item(
            "CONFIGURED", "local tools", "cfn-lint and cfn-guard found (PATH or .tools/.venv)"
        )
    return item(
        "PENDING",
        "local tools",
        f"not found: {', '.join(missing)}",
        "python scripts/project.py bootstrap",
    )


def pipeline_item(root: Path, ci: str) -> Item:
    name = "pipeline environments"
    if ci != "bitbucket":
        return item("NOT_APPLICABLE", name, f"CI provider is {ci}: no deployment pipeline")
    try:
        text = (root / "bitbucket-pipelines.yml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return item("FAILED", name, "bitbucket-pipelines.yml is missing", "restore the pipeline")
    wired = sorted(set(re.findall(r"^\s*deployment:\s*([a-z][a-z0-9-]*)\s*$", text, re.M)))
    conf = base(root)[1] + "deployment/environments.conf"
    try:
        rows = read_rows(base(root)[0] / "deployment/environments.conf")
    except OSError:
        rows = []
    configured = [(row[0], row[1]) for row in rows if len(row) == 7]
    if not configured:
        return item(
            "GENERATED",
            name,
            f"bitbucket-pipelines.yml is wired for: {', '.join(wired) or 'none'}; "
            f"{conf} has no rows yet",
            f"use these environment names in {conf}, or rename them in the pipeline "
            "(docs/START_HERE.md stage 3)",
        )
    missing = [
        env
        for branch, env in configured
        if env not in wired
        or not re.search(rf"^\s+['\"]?{re.escape(branch)}['\"]?:\s*$", text, re.M)
    ]
    if missing:
        return item(
            "FAILED",
            name,
            f"no branch pipeline or deployment step in bitbucket-pipelines.yml for: "
            f"{', '.join(missing)} (wired: {', '.join(wired) or 'none'})",
            "add or rename the pipeline entries for these environments "
            "(docs/START_HERE.md stage 3)",
        )
    # The template's execute-reviewed step requires branch == environment name unless an
    # environment overrides it with its own branch check (as the generator does).
    sample = '"$BITBUCKET_BRANCH" = "$BITBUCKET_DEPLOYMENT_ENVIRONMENT"' in text
    renamed = [
        env
        for branch, env in configured
        if branch != env and f'"$BITBUCKET_BRANCH" = {branch} ]' not in text
    ]
    if renamed and sample:
        return item(
            "FAILED",
            name,
            "bitbucket-pipelines.yml still requires branch == environment name, but "
            f"{', '.join(renamed)} deploy from another branch: execute-reviewed would always stop",
            "replace that guard with the branch of each environment, or regenerate with "
            "--environments name=branch (docs/START_HERE.md stage 3)",
        )
    manual = re.search(r'\[ "\$BITBUCKET_BRANCH" = ([A-Za-z0-9/_.-]+) \]', text)
    if manual and manual.group(1) not in {branch for branch, _ in configured}:
        return item(
            "FAILED",
            name,
            f"deploy-<env>-manual only runs from branch {manual.group(1)}, "
            "which no configured environment uses",
            "rename the manual deploy pipeline and its branch check (docs/START_HERE.md stage 3)",
        )
    names = ", ".join(env for _, env in configured)
    return item("CONFIGURED", name, f"bitbucket-pipelines.yml deploys: {names}")


def environments_item(root: Path) -> Item:
    conf = base(root)[1] + "deployment/environments.conf"
    rows = environments(root)
    if isinstance(rows, str):
        return item(
            "FAILED",
            "environments",
            rows,
            f"fix {conf} (docs/START_HERE.md stage 3)",
        )
    if not rows:
        return item(
            "PENDING",
            "environments",
            f"no configured row in {conf}",
            f"edit {conf} (docs/START_HERE.md stage 3)",
        )
    listing = ", ".join(f"{name} ({region})" for name, region in rows)
    return item("CONFIGURED", "environments", f"{conf}: {listing}")


def workspace_item(root: Path, ci: str) -> Item:
    name = "Bitbucket workspace in OIDC trust"
    if ci != "bitbucket":
        return item("NOT_APPLICABLE", name, f"CI provider is {ci}: no Bitbucket OIDC trust")
    path = base(root)[0] / "stacks/bootstrap/deployment-identities.yaml"
    shown = path.relative_to(root).as_posix()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return item(
            "FAILED", name, f"{shown} is missing", "regenerate or restore the bootstrap template"
        )
    if PLACEHOLDER in text:
        return item(
            "PENDING",
            name,
            f"{shown} still contains {PLACEHOLDER}",
            f"replace {PLACEHOLDER} in {shown} with the workspace slug",
        )
    return item("CONFIGURED", name, f"{shown} has no {PLACEHOLDER} placeholder")


def receipt_item(root: Path) -> Item:
    name = "local validation receipt"
    receipt = root / RECEIPT
    if not receipt.is_file() or receipt.is_symlink():
        return item("PENDING", name, f"{RECEIPT} not found", CHECK)
    again = f"inputs changed since validation or receipt invalid; run {CHECK} again"
    listed: dict[str, str] = {}
    try:
        for line in receipt.read_bytes().decode("ascii").splitlines():
            match = RECEIPT_LINE.fullmatch(line)
            if not match:
                return item("FAILED", name, f"{RECEIPT} is malformed", again)
            path = match.group(2)
            if path.startswith("/") or ".." in path:
                return item("FAILED", name, f"{RECEIPT} has an unsafe path", again)
            listed[path] = match.group(1)
    except (OSError, UnicodeDecodeError):
        return item("FAILED", name, f"{RECEIPT} is unreadable", again)
    infra, prefix = base(root)
    required = [f"{prefix}stacks/catalog.conf", f"{prefix}deployment/environments.conf"]
    try:
        required += [
            f"{prefix}{row[2]}" for row in read_rows(infra / "stacks/catalog.conf") if len(row) > 2
        ]
    except OSError:
        return item("FAILED", name, f"{prefix}stacks/catalog.conf is missing", again)
    for path in required:
        if path not in listed:
            return item("FAILED", name, f"{RECEIPT} does not cover {path}", again)
    for path, digest in listed.items():
        target = root / path
        try:
            actual = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else ""
        except OSError:
            actual = ""
        if actual != digest:
            return item("FAILED", name, f"{path} differs from {RECEIPT}", again)
    return item(
        "LOCALLY_VALIDATED", name, f"{RECEIPT} covers {len(listed)} files and every SHA-256 matches"
    )


def find_bash() -> str | None:
    if sys.platform == "win32":
        git_bash = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Git/bin/bash.exe"
        if git_bash.is_file():
            return str(git_bash)
    return shutil.which("bash")


def aws_item(root: Path, env: str) -> Item:
    name = "AWS OIDC provider and IAM roles"
    command = f"bash scripts/bootstrap.sh status {env}"
    if not ENV_NAME.fullmatch(env):
        return item(
            "FAILED",
            name,
            "invalid environment name",
            "pass --aws <environment> from environments.conf",
        )
    bash = find_bash()
    if bash is None:
        return item("PENDING", name, "Bash not found", f"install Git Bash, then run: {command}")
    try:
        result = subprocess.run(
            [bash, "scripts/bootstrap.sh", "status", env],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return item(
            "PENDING",
            name,
            f"{type(error).__name__} running bootstrap.sh status",
            f"run: {command}",
        )
    lines = [
        mask(line.strip())
        for line in (result.stdout + "\n" + result.stderr).splitlines()
        if line.strip()
    ]
    # Lines about variables exported in this shell describe local session state, not AWS.
    local = re.compile(r"MANUAL\s+(export BOOTSTRAP_|set deployment variable )")
    open_lines = [
        line
        for line in lines
        if re.match(r"(CREATE|BLOCKED|MANUAL)\b", line) and not local.match(line)
    ]
    hints = len([line for line in lines if local.match(line)])
    proven = any(line.startswith("OK") and "IAM OIDC provider exists" in line for line in lines)
    proven = proven and any(line.startswith("OK") and "bootstrap stack" in line for line in lines)
    if result.returncode == 0 and not open_lines and proven:
        note = f"; {hints} local variable hint(s) not counted" if hints else ""
        return item(
            "EXTERNALLY_VERIFIED",
            name,
            f"bootstrap.sh status {env}: provider and bootstrap stack OK{note}",
        )
    summary = "; ".join(open_lines[:4]) or (lines[-1] if lines else f"exit {result.returncode}")
    state = "FAILED" if any(line.startswith("BLOCKED") for line in open_lines) else "PENDING"
    return item(
        state,
        name,
        f"bootstrap.sh status {env}: {summary}",
        f"resolve the listed step, then rerun: {command}",
    )


def external_items(
    root: Path, ci: str, aws_env: str | None, envs: list[tuple[str, str]] | str
) -> list[Item]:
    names = [
        "AWS OIDC provider and IAM roles",
        "CI deployment variables",
        "OIDC authentication",
        "first reviewed deployment",
    ]
    if ci != "bitbucket":
        reason = "GitHub is validation-only" if ci == "github" else "no CI provider selected"
        return [item("NOT_APPLICABLE", n, f"{reason}: nothing to verify") for n in names]
    env = envs[0][0] if isinstance(envs, list) and envs else "<env>"
    first = aws_item(root, aws_env) if aws_env else None
    provider = first or item(
        "PENDING",
        names[0],
        "not verifiable from files",
        f"bash scripts/bootstrap.sh status {env}  (or rerun with --aws {env})",
    )
    note = "provable only by a pipeline run"
    return [
        provider,
        item(
            "PENDING",
            names[1],
            f"{note}; set as variables of each Bitbucket deployment environment",
            f"set the account and role variables named in {base(root)[1]}deployment/"
            "environments.conf (docs/START_HERE.md stage 6)",
        ),
        item(
            "PENDING",
            names[2],
            f"{note}",
            f"run the custom pipeline test-{env}-oidc in Bitbucket",
        ),
        item(
            "PENDING",
            names[3],
            "requires a reviewed change set and human approval",
            f"enable a stack for {env} in {base(root)[1]}stacks/catalog.conf, push to its "
            "branch and review the change set (docs/START_HERE.md stage 7)",
        ),
    ]


def collect(root: Path, aws_env: str | None = None) -> list[Item]:
    infra, prefix = base(root)
    needed = [
        infra / "stacks/catalog.conf",
        infra / "deployment/environments.conf",
        infra / "stacks/bootstrap/deployment-identities.yaml",
    ]
    missing = [p.relative_to(root).as_posix() for p in needed if not p.is_file()]
    if missing:
        files = item(
            "FAILED",
            "project files",
            f"missing: {', '.join(missing)}",
            "regenerate or restore the missing files (agentready doctor)",
        )
    else:
        files = item(
            "GENERATED",
            "project files",
            f"{prefix}stacks/catalog.conf, {prefix}deployment/environments.conf, "
            "bootstrap template present",
        )
    ci = ci_provider(root)
    if ci == "bitbucket":
        provider = item(
            "GENERATED",
            "CI provider: Bitbucket pipeline",
            "bitbucket-pipelines.yml generated (not verified by a run)",
        )
    elif ci == "github":
        provider = item(
            "GENERATED",
            "CI provider: GitHub validation workflow",
            ".github/workflows/ci.yml generated (not verified by a run)",
        )
    else:
        provider = item("NOT_APPLICABLE", "CI provider", "no CI provider selected")
    items = [files, tools_item(root), environments_item(root), provider]
    if ci == "github":
        items.append(
            item(
                "NOT_APPLICABLE",
                "CI deployment pipeline",
                "GitHub is validation-only; no deployment workflow exists",
            )
        )
    items.append(pipeline_item(root, ci))
    items.append(workspace_item(root, ci))
    items.append(receipt_item(root))
    items += external_items(root, ci, aws_env, environments(root))
    return items


def render_text(items: list[Item]) -> str:
    out = []
    for entry in items:
        out.append(f"{entry['state']:<19} {entry['item']}")
        out.append(f"    evidence: {entry['evidence']}")
        if entry["state"] in ("PENDING", "FAILED"):
            out.append(f"    next: {entry['next']}")
    out.append("")
    out.append(
        "NEXT: "
        + (next_action(items) or "nothing pending; setup is complete up to the first deployment")
    )
    out.append("Legend: " + LEGEND)
    return "\n".join(out) + "\n"


def next_action(items: list[Item]) -> str:
    for entry in items:
        if entry["state"] in ("PENDING", "FAILED"):
            return f"{entry['next']} ({entry['item']})"
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--aws", metavar="ENV", help="also run the read-only bootstrap.sh status ENV"
    )
    arguments = parser.parse_args(argv)
    items = collect(ROOT, arguments.aws)
    if arguments.format == "json":
        payload = {"items": items, "next": next_action(items), "legend": LEGEND}
        print(json.dumps(payload, indent=2))
    else:
        sys.stdout.write(render_text(items))
    return 1 if any(entry["state"] == "FAILED" for entry in items) else 0


if __name__ == "__main__":
    raise SystemExit(main())
