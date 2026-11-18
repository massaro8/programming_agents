"""Shared offline infrastructure stage selection."""

import os
import shutil
import sys
from pathlib import Path

from infrastructure_tools import find_tool, find_yaml_python


def commands(root):
    tools = {name: find_tool(root, name) for name in ("cfn-lint", "cfn-guard")}
    missing = [name for name, location in tools.items() if location is None]
    yaml_python = find_yaml_python(root)
    if missing or yaml_python is None:
        raise ValueError(
            "Missing required tools: "
            + ", ".join(missing or ["PyYAML (installed with cfn-lint)"])
            + ". Run python scripts/project.py bootstrap to prepare .tools executables "
            "(or install cfn-lint in .venv). "
            "Download Guard from https://github.com/aws-cloudformation/"
            "cloudformation-guard/releases. Add local executables to PATH; see README.md."
        )
    from local_paths import local_path
    from template_checks import guard_rule_files, rule_set_for

    infrastructure = "infrastructure/" if (root / "infrastructure").is_dir() else ""
    commands = [
        ("environment contracts", [sys.executable, "scripts/environment_contracts.py", "check"]),
        ("template checks", [yaml_python, "scripts/template_checks.py"]),
        ("pipeline", [yaml_python, "scripts/pipeline_check.py"]),
    ]
    git_bash = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Git/bin/bash.exe"
    bash = str(git_bash) if sys.platform == "win32" and git_bash.is_file() else shutil.which("bash")
    if not bash:
        raise ValueError("Missing Bash 4+; install Git Bash on Windows and add its bin to PATH")
    commands.append(("stack catalog", [bash, "scripts/deploy.sh", "catalog"]))
    for script in ("cfn_lib.sh", "deploy.sh", "validate.sh", "bootstrap.sh"):
        commands.append(("shell syntax", [bash, "-n", "scripts/" + script]))
    for template in sorted(local_path(root, infrastructure + "stacks").rglob("*")):
        template = local_path(root, template.relative_to(root).as_posix())
        if template.suffix.lower() in (".yaml", ".yml", ".json") and template.is_file():
            commands.append(("cfn-lint", [tools["cfn-lint"], str(template)]))
            # The template's location selects its rule sets; nothing inside it can opt out.
            for rules in guard_rule_files(rule_set_for(template, root), root):
                commands.append(
                    (
                        "Guard",
                        [
                            tools["cfn-guard"],
                            "validate",
                            "--rules",
                            str(rules),
                            "--data",
                            str(template),
                        ],
                    )
                )
    commands.append(("engine tests", [bash, infrastructure + "tests/engine/run.sh"]))
    commands.append(("bootstrap tests", [bash, infrastructure + "tests/bootstrap/run.sh"]))
    commands.append(("negative fixtures", [sys.executable, "scripts/fixture_check.py"]))
    return commands
