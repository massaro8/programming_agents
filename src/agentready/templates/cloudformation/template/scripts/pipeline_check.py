#!/usr/bin/env python3
"""Offline lint of bitbucket-pipelines.yml against the deployment safety policy.

Usage: python scripts/pipeline_check.py [path-to-bitbucket-pipelines.yml]
Checks: CI-01 manual first step, CI-02 OIDC/deployment/static keys, CI-03 pinned images (digest
for OIDC and installing steps) and no installs in OIDC steps, CI-04 branch guard (an actual
comparison), CI-05 reserved (custom allowed-values vs catalog; not implemented), CI-06
validation before deploy (pipes and imported pipelines cannot be verified and fail), CI-07 no
bootstrap in any pipeline, CI-08 the validation step before an engine step publishes the
validation receipt (artifacts: .validation/**) that scripts/deploy.sh requires.

Needs PyYAML (installed together with cfn-lint). Output lines are
`pipeline_check: <ID>: <pipeline>/<step index>: <message>`; exit status 1 when any check fails.

Engine enforcement (scripts/deploy.sh): every mode, including the no-argument and --manual pipeline
aliases, first requires BITBUCKET_BRANCH and BITBUCKET_DEPLOYMENT_ENVIRONMENT to match the
environment's row in deployment/environments.conf. CI-04 therefore only demands an additional inline
branch guard in custom pipelines that use the explicit plan/execute forms (they accept arbitrary
stack identifiers or change-set ARNs) and in bootstrap commands.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

# Project-owned policy. Edit deliberately; weakening any of these is a security decision.
VALIDATION_IN_CI = True  # CI-06: validate (credential-free) before any deploying step.
DEPLOY_COMMANDS = ("scripts/deploy.sh", "scripts/bootstrap.sh")
# Direct AWS CLI writes are deployments too (CI-06), whatever wrapper runs them.
AWS_WRITE = re.compile(
    r"(?:^|[\s;&|(])aws\s+(?:--?\S+\s+)*(?:cloudformation\s+(?:deploy|create-stack|update-stack|delete-stack|"
    r"create-change-set|execute-change-set|create-stack-set|update-stack-set|delete-stack-set)|"
    r"iam\s+(?:create|put|attach|update|delete|add|remove|detach)-)"
)
READ_ONLY_DEPLOY_ARGUMENTS = ("catalog", "--auth-only", "inspect")  # never change AWS state
ALIAS_DEPLOY_ARGUMENTS = ("", "--manual")  # branch-checked by the engine itself (see header)
INSTALLERS = ("pip", "pip3", "curl", "wget", "apt", "apt-get", "dnf", "yum", "npm", "uv")
# A validation step must run one of these as a whole script line (no ||, ;, && or echo around it).
VALIDATION_LINES = frozenset(
    {
        "python scripts/project.py check",
        "python3 scripts/project.py check",
        "bash scripts/validate.sh",
    }
)
BRANCH_COMPARISON = re.compile(
    r"\[\[?\s*\"?\$\{?BITBUCKET_BRANCH\}?\"?\s*(==?|!=)"
    r"|\[\[?\s*\S+\s*(==?|!=)\s*\"?\$\{?BITBUCKET_BRANCH"
    r"|case\s+\"?\$\{?BITBUCKET_BRANCH"
)
STATIC_AWS_KEYS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
GROUPS = ("branches", "pull-requests", "tags", "custom")
EXACT_TAG = re.compile(r"^v?\d+\.\d+\.\d+")
WRAPPERS = {"sudo", "exec", "command", "env", "time", "{", "(", "!", "then", "do"}


def flatten(items: Any, group: Any = None, deployment: Any = None) -> list[dict[str, Any]]:
    """Return the steps of a pipeline in order, expanding parallel and stage groups.

    Steps of one `parallel` block share a group number: they run concurrently, so a
    validation step there does not precede a deployment step of the same block. Steps of a
    `stage` inherit the stage's `deployment` environment.
    """
    steps: list[dict[str, Any]] = []
    for position, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("step"), dict):
            step = {**item["step"], "__group__": group}
            if deployment and not step.get("deployment"):
                step["deployment"] = deployment
            steps.append(step)
        for key in ("parallel", "stage"):
            inner = item.get(key)
            inherited = deployment
            if isinstance(inner, dict):
                if key == "stage":
                    inherited = inner.get("deployment") or deployment
                inner = inner.get("steps")
            if isinstance(inner, list):
                inner_group = (id(item), position) if key == "parallel" else group
                steps.extend(flatten(inner, inner_group, inherited))
    return steps


def first_item_manual(first: dict[str, Any]) -> bool:
    """True when the first pipeline item (step, parallel or stage) starts with a manual trigger."""
    if isinstance(first.get("step"), dict):
        return first["step"].get("trigger") == "manual"
    for key in ("parallel", "stage"):
        inner = first.get(key)
        if not inner:
            continue
        if isinstance(inner, dict):
            if key == "stage" and inner.get("trigger") == "manual":
                return True
            inner = inner.get("steps")
        wrapped = [i["step"] for i in inner or [] if isinstance(i, dict) and "step" in i]
        inner_steps = [s for s in wrapped if isinstance(s, dict)]
        if key == "parallel":
            return any(s.get("trigger") == "manual" for s in inner_steps)
        return bool(inner_steps) and inner_steps[0].get("trigger") == "manual"
    return False


def pipelines(config: dict[str, Any]) -> list[tuple[str, str, list[Any]]]:
    """Yield (group, qualified name, raw items) for every pipeline."""
    found: list[tuple[str, str, list[Any]]] = []
    root = config.get("pipelines") or {}

    def normalise(items: Any) -> list[Any] | None:
        if isinstance(items, list):
            return items
        if isinstance(items, str):
            return [{"import": items}]
        if isinstance(items, dict) and "import" in items:
            return [items]
        return None

    default = normalise(root.get("default"))
    if default is not None:
        found.append(("default", "default", default))
    for group in GROUPS:
        entries = root.get(group) or {}
        if isinstance(entries, dict):
            for name, items in entries.items():
                normalised = normalise(items)
                if normalised is not None:
                    found.append((group, f"{group}/{name}", normalised))
    return found


def commands(step: dict[str, Any]) -> list[str]:
    return [line for line in step.get("script") or [] if isinstance(line, str)]


def segments(line: str) -> list[list[str]]:
    """Split one script line into commands and tokens (approximate shell tokenisation)."""
    result = []
    for part in re.split(r"&&|\|\||[;|\n(){}]", line):
        words = part.split()
        while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or words[0] in WRAPPERS):
            words = words[1:]
        if words:
            result.append(words)
    return result


def installer(line: str) -> str | None:
    for words in segments(line):
        name = words[0].rsplit("/", 1)[-1]
        if name in INSTALLERS:
            return name
        if re.match(r"^python3?(\.\d+)?$", name) and words[1:3] == ["-m", "pip"]:
            return "pip"
    return None


def deploy_invocations(line: str) -> list[tuple[str, str]]:
    """Return (command, first argument) for every DEPLOY_COMMAND invocation in the line.

    Matches the script by basename (`./deploy.sh` after `cd scripts` counts too).
    """
    found: list[tuple[str, str]] = []
    for command in DEPLOY_COMMANDS:
        name = command.rsplit("/", 1)[-1]
        for match in re.finditer(r"(?:^|[\s/'\"])" + re.escape(name) + r"(?:\s+(\S+))?", line):
            found.append((command, (match.group(1) or "").strip("\"'")))
    return found


def step_invocations(step: dict[str, Any]) -> list[tuple[str, str]]:
    return [inv for line in commands(step) for inv in deploy_invocations(line)]


def is_read_only(invocation: tuple[str, str]) -> bool:
    return invocation[0] == "scripts/deploy.sh" and invocation[1] in READ_ONLY_DEPLOY_ARGUMENTS


def is_deploying(step: dict[str, Any]) -> bool:
    """True when the step can change AWS state.

    A step with `oidc: true` or `deployment` is deploying unless it runs at least one deploy
    engine command and every such command is read-only (`--auth-only`, `inspect`, `catalog`).
    """
    if any(AWS_WRITE.search(line) for line in commands(step)):
        return True
    invocations = step_invocations(step)
    if not all(is_read_only(inv) for inv in invocations):
        return True
    return bool((step.get("oidc") or step.get("deployment")) and not invocations)


def runs_engine(step: dict[str, Any]) -> bool:
    if any(AWS_WRITE.search(line) for line in commands(step)):
        return True
    return any(
        not (command == "scripts/deploy.sh" and argument == "catalog")
        for command, argument in step_invocations(step)
    )


def has_pipe(step: dict[str, Any]) -> bool:
    return any(
        isinstance(entry, dict) and "pipe" in entry
        for key in ("script", "after-script")
        for entry in step.get(key) or []
    )


def is_validation(step: dict[str, Any]) -> bool:
    """A credential-free step whose script runs the project check as a plain, unconditional line."""
    return (
        not step.get("condition")
        and not step.get("oidc")
        and not step.get("deployment")
        and any(line.strip() in VALIDATION_LINES for line in commands(step))
    )


def publishes_receipt(step: dict[str, Any]) -> bool:
    """CI-08: the receipt written by project.py check must reach the deploy steps as an artifact."""
    artifacts = step.get("artifacts")
    if isinstance(artifacts, dict):
        artifacts = artifacts.get("paths")
    return isinstance(artifacts, list) and any(
        str(path).strip()
        in (".validation/**", ".validation/*", ".validation/deploy-receipt.sha256")
        for path in artifacts
    )


DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")


def image_name(image: Any) -> str | None:
    if isinstance(image, dict):
        image = image.get("name")
    return image if isinstance(image, str) else None


def image_problem(image: str) -> str | None:
    if "@sha256:" in image:
        return None
    last = image.rsplit("/", 1)[-1]
    if ":" not in last:
        return f"image {image} has no tag or digest"
    if not EXACT_TAG.match(last.split(":", 1)[1]):
        return f"image {image} is not pinned to a digest or an exact version tag"
    return None


def declared_static_keys(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in STATIC_AWS_KEYS:
                found.append(key)
            if key == "name" and value in STATIC_AWS_KEYS:
                found.append(str(value))
            found.extend(declared_static_keys(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(declared_static_keys(value))
    elif isinstance(node, str):
        found.extend(re.findall(r"\b(AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY)=", node))
    return found


def check(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    def fail(ident: str, where: str, message: str) -> None:
        errors.append(f"pipeline_check: {ident}: {where}: {message}")

    global_image = image_name(config.get("image"))
    if global_image and (problem := image_problem(global_image)):
        fail("CI-03", "global", problem)
    for key in sorted(set(declared_static_keys(config))):
        fail("CI-02", "global", f"static AWS credential {key} must not be declared")
    for group, name, items in pipelines(config):
        first = next(
            (i for i in items if isinstance(i, dict) and "variables" not in i), None
        )  # custom pipelines may start with a variables block
        if first is not None and first_item_manual(first):
            fail("CI-01", f"{name}/0", "the first step must not be trigger: manual")
        if any(isinstance(i, dict) and "import" in i for i in items):
            fail("CI-06", f"{name}/0", "imported pipelines cannot be verified; inline the steps")
        steps = flatten(items)
        first_deploy: int | None = None
        validated_groups: list[Any] = []
        if any(runs_engine(step) for step in steps):
            for index, step in enumerate(steps):
                if is_validation(step) and not publishes_receipt(step):
                    fail(
                        "CI-08",
                        f"{name}/{index}",
                        "validation step must publish artifacts: .validation/** (deploy receipt)",
                    )
        for index, step in enumerate(steps):
            where = f"{name}/{index}"
            image = image_name(step.get("image")) or global_image
            if image is None:
                fail("CI-03", where, "no image: Bitbucket would use an unpinned default image")
            elif step.get("image") and (problem := image_problem(image)):
                fail("CI-03", where, problem)
            if has_pipe(step):
                fail("CI-06", where, "pipe: entries cannot be verified; call the engine instead")
            installs = sorted({i for line in commands(step) if (i := installer(line))})
            if step.get("oidc") and installs:
                fail("CI-03", where, f"OIDC step must not install tools ({', '.join(installs)})")
            if installs and not step.get("oidc") and image and "@sha256:" not in image:
                fail("CI-03", where, "a step that installs tools must use a digest-pinned image")
            if step.get("oidc") and image and not DIGEST.search(image):
                fail("CI-03", where, "an OIDC step (AWS credentials) needs a digest-pinned image")
            if runs_engine(step):
                if step.get("oidc") is not True:
                    fail("CI-02", where, "a step running a deploy command needs oidc: true")
                if not step.get("deployment"):
                    fail("CI-02", where, "a step running a deploy command needs deployment")
            if any(command == "scripts/bootstrap.sh" for command, _ in step_invocations(step)):
                fail(
                    "CI-07", where, "IAM bootstrap is an operator procedure, never a pipeline step"
                )
            group_id = step.get("__group__")
            validated = any(g is None or g != group_id for g in validated_groups)
            if is_validation(step):
                validated_groups.append(group_id)
            if is_deploying(step):
                if first_deploy is None:
                    first_deploy = index
                if VALIDATION_IN_CI and not validated:
                    fail("CI-06", where, "a credential-free validation step must run before deploy")
                if group == "custom":
                    lines = commands(step)
                    for position, line in enumerate(lines):
                        for found in deploy_invocations(line):
                            if found[0] == "scripts/deploy.sh" and (
                                found[1] in ALIAS_DEPLOY_ARGUMENTS or is_read_only(found)
                            ):
                                continue
                            if not any(
                                BRANCH_COMPARISON.search(earlier)
                                for earlier in lines[: position + 1]
                            ):
                                fail(
                                    "CI-04",
                                    where,
                                    "compare $BITBUCKET_BRANCH before this deploy command",
                                )
    return errors


def main(argv: list[str]) -> int:
    path = (
        Path(argv[1])
        if len(argv) > 1
        else Path(__file__).resolve().parents[1] / "bitbucket-pipelines.yml"
    )
    if not path.is_file():
        print(f"pipeline_check: {path.name} not found; nothing to check (Bitbucket not used)")
        return 0
    try:
        import yaml
    except ImportError:
        print(
            "pipeline_check: PyYAML is required; run with the interpreter that has cfn-lint "
            "installed (python -m pip install cfn-lint==1.57.2 pulls in PyYAML)",
            file=sys.stderr,
        )
        return 1
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        print("pipeline_check: CI-00: file: pipeline file is not a YAML mapping")
        return 1
    errors = check(config)
    for line in errors:
        print(line)
    if not errors:
        print("pipeline_check: ok")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
