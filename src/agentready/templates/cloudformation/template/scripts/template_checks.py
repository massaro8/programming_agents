"""Static CloudFormation checks that Guard cannot express, plus Guard rule-set selection.

Usage:
  python scripts/template_checks.py            check every template under stacks/
  python scripts/template_checks.py preflight <template>
                                               full static preflight of one template
                                               (cfn-lint, Guard rule sets, checks below);
                                               used by scripts/bootstrap.sh before any AWS write
  python scripts/template_checks.py receipt    record SHA-256 of the validated deployment inputs in
                                               .validation/deploy-receipt.sha256 (last stage of
                                               project.py check; scripts/deploy.sh refuses to
                                               plan or execute without a matching receipt)

Checks (IDs appear in messages; see docs/agent/standards/cloudformation.md):
  TPL-01  no Outputs.*.Export and no Fn::ImportValue (wire stacks by same-named outputs)
  TPL-02  no literal 12-digit account IDs and no literal `arn:aws:` partitions
  TPL-03  ManagedPolicyArns never Ref a template parameter (value not determinable)
  TPL-04  a parameter used as an OIDC `sub` value has an anchored AllowedPattern without
          `.*`, `.+` or alternation, and no Default
  TPL-05  no Transform, Fn::Transform, nested stacks or AWS::Serverless resources (macros
          and nested templates are not visible to the static checks)
  TPL-06  a parameter used as a federated principal has an AllowedPattern for an IAM
          OIDC provider ARN and no Default
Requires PyYAML (installed with cfn-lint); run with the interpreter that provides it.
Rule sets: stacks/bootstrap/** -> security + bootstrap; every other stack -> security
+ workload. Fixtures declare their rule set in Metadata.TestExpectation.RuleSet.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
ACCOUNT_LITERAL = re.compile(r"(?<![0-9])[0-9]{12}(?![0-9])")
RULE_SETS = {
    "security": ("security",),
    "workload": ("security", "workload"),
    "bootstrap": ("security", "bootstrap"),
}


def infrastructure_base(root: Path = ROOT) -> Path:
    return root / "infrastructure" if (root / "infrastructure").is_dir() else root


def rule_set_for(template: Path, root: Path = ROOT) -> str:
    """Location decides the rule set; nothing in the template can opt out."""
    relative = template.resolve().relative_to(infrastructure_base(root).resolve()).as_posix()
    if relative.startswith("stacks/bootstrap/"):
        return "bootstrap"
    if relative.startswith("stacks/"):
        return "workload"
    return "security"


def guard_rule_files(rule_set: str, root: Path = ROOT) -> list[Path]:
    policies = infrastructure_base(root) / "policies"
    return [policies / f"{name}.guard" for name in RULE_SETS[rule_set]]


def _loader():
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def intrinsic(loader, suffix, node):
        name = "Ref" if suffix == "Ref" else f"Fn::{suffix}"
        if isinstance(node, yaml.ScalarNode):
            value = loader.construct_scalar(node)
            if suffix == "GetAtt":
                value = value.split(".", 1)
        elif isinstance(node, yaml.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            value = loader.construct_mapping(node, deep=True)
        return {name: value}

    Loader.add_multi_constructor("!", intrinsic)
    return Loader


def load_template(path: Path) -> dict:
    import yaml

    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if path.suffix.lower() == ".json" else yaml.load(text, Loader=_loader())
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a CloudFormation mapping")
    return data


def _walk(node, path=()):
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, (*path, str(key)))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, (*path, str(index)))


def problems(path: Path) -> list[str]:
    data = load_template(path)
    parameters = data.get("Parameters") or {}
    found: list[str] = []
    for name, output in (data.get("Outputs") or {}).items():
        if isinstance(output, dict) and "Export" in output:
            found.append(f"TPL-01 output {name} declares Export")
    if "Transform" in data:
        found.append("TPL-05 template Transform (macros are not statically checked)")
    for name, resource in (data.get("Resources") or {}).items():
        kind = resource.get("Type", "") if isinstance(resource, dict) else ""
        if kind == "AWS::CloudFormation::Stack" or str(kind).startswith("AWS::Serverless::"):
            found.append(f"TPL-05 resource {name} of type {kind} is not statically checked")
    for where, node in _walk(data):
        if isinstance(node, dict) and "Fn::Transform" in node:
            found.append(f"TPL-05 Fn::Transform at {'/'.join(where)}")
        if where and where[-1] == "Federated" and isinstance(node, dict) and "Ref" in node:
            parameter = parameters.get(node["Ref"])
            pattern = parameter.get("AllowedPattern", "") if isinstance(parameter, dict) else ""
            if (
                not pattern.startswith("^arn:")
                or ":oidc-provider/" not in pattern
                or "|" in pattern
                or "Default" in (parameter or {})
            ):
                found.append(
                    f"TPL-06 federated principal parameter {node['Ref']} needs an OIDC provider "
                    "AllowedPattern and no Default"
                )
        location = "/".join(where)
        if isinstance(node, dict) and "Fn::ImportValue" in node:
            found.append(f"TPL-01 Fn::ImportValue at {location}")
        if isinstance(node, str) and not (where and where[0] == "Description"):
            if ACCOUNT_LITERAL.search(node):
                found.append(f"TPL-02 literal account-like number at {location}")
            if "arn:aws:" in node:
                found.append(
                    f"TPL-02 literal partition arn:aws: at {location} (use ${{AWS::Partition}})"
                )
        if (
            len(where) >= 2
            and where[-2] == "ManagedPolicyArns"
            and isinstance(node, dict)
            and node.get("Ref") in parameters
        ):
            found.append(
                f"TPL-03 ManagedPolicyArns references parameter {node['Ref']} at {location}"
            )
        if where and where[-1].endswith(":sub") and isinstance(node, dict) and "Ref" in node:
            parameter = parameters.get(node["Ref"])
            pattern = parameter.get("AllowedPattern", "") if isinstance(parameter, dict) else ""
            if (
                not isinstance(parameter, dict)
                or not (pattern.startswith("^") and pattern.endswith("$"))
                or any(token in pattern for token in (".*", ".+", "|"))
                or "Default" in parameter
            ):
                found.append(
                    f"TPL-04 OIDC sub parameter {node['Ref']} needs an anchored "
                    "AllowedPattern without .*, .+ or | and no Default"
                )
    return found


def check_all(root: Path = ROOT) -> int:
    failures = 0
    base = infrastructure_base(root)
    for path in sorted((base / "stacks").rglob("*")):
        if path.suffix.lower() not in (".yaml", ".yml", ".json") or not path.is_file():
            continue
        for problem in problems(path):
            print(f"{path.relative_to(root).as_posix()}: {problem}")
            failures += 1
    if failures:
        return 1
    print("Template static checks passed")
    return 0


def preflight(template: Path, root: Path = ROOT) -> int:
    """Everything that must hold before a template reaches AWS. Missing tools fail."""
    from infrastructure_tools import find_tool

    tools = {name: find_tool(root, name) for name in ("cfn-lint", "cfn-guard")}
    missing = sorted(name for name, location in tools.items() if location is None)
    if missing:
        print("preflight: missing required tools: " + ", ".join(missing), file=sys.stderr)
        return 1
    if not template.is_file():
        print(f"preflight: missing template {template}", file=sys.stderr)
        return 1
    status = 0
    for problem in problems(template):
        print(f"preflight: {problem}", file=sys.stderr)
        status = 1
    commands = [[tools["cfn-lint"], str(template)]]
    for rules in guard_rule_files(rule_set_for(template, root), root):
        commands.append(
            [tools["cfn-guard"], "validate", "--rules", str(rules), "--data", str(template)]
        )
    for command in commands:
        result = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
        if result.returncode:
            print(result.stdout + result.stderr, file=sys.stderr)
            print(
                f"preflight: {Path(command[0]).name} failed (exit {result.returncode})",
                file=sys.stderr,
            )
            status = 1
    if status == 0:
        print(f"preflight passed: {template.as_posix()}", file=sys.stderr)
    return status


RECEIPT = ".validation/deploy-receipt.sha256"


def deployment_inputs(root: Path = ROOT) -> list[Path]:
    """Files whose content scripts/deploy.sh sends to AWS or uses to choose what to send."""
    base = infrastructure_base(root)
    files = [base / "stacks/catalog.conf", base / "deployment/environments.conf"]
    files += sorted(
        path
        for path in (base / "stacks").rglob("*")
        if path.is_file() and path.suffix.lower() in (".yaml", ".yml", ".json")
    )
    return files


def write_receipt(root: Path = ROOT) -> int:
    """Written only after every earlier check stage passed (project.py stops at the first failure).

    The format is exactly `sha256sum` output so the deploy image needs nothing but coreutils.
    A receipt binds the deployment to validated bytes; it is not a signature: writing one by hand
    is a deliberate bypass, outside what this guard prevents.
    """
    import hashlib

    lines = []
    for path in deployment_inputs(root):
        if not path.is_file() or path.is_symlink():
            print(f"receipt: missing or unsafe deployment input {path}", file=sys.stderr)
            return 1
        relative = path.relative_to(root).as_posix()
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", relative):
            print(f"receipt: unsupported file name {relative}", file=sys.stderr)
            return 1
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {relative}\n")
    receipt = root / RECEIPT
    receipt.parent.mkdir(exist_ok=True)
    receipt.write_text("".join(lines), encoding="ascii", newline="\n")
    print(f"Validation receipt written: {RECEIPT} ({len(lines)} files)")
    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        import yaml  # noqa: F401
    except ImportError:
        print(
            "template_checks: PyYAML unavailable; run with the interpreter that has cfn-lint "
            "(python scripts/project.py bootstrap prepares .tools/.venv)",
            file=sys.stderr,
        )
        return 1
    try:
        if not arguments:
            return check_all()
        if arguments == ["receipt"]:
            return write_receipt()
        if len(arguments) == 2 and arguments[0] == "preflight":
            return preflight(Path(arguments[1]).resolve())
    except (OSError, ValueError) as exc:
        print(f"template_checks: {exc}", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
