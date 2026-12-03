"""Catalog and optional deployment are shipped, independent, and safe by default."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from agentready.doctor.inspector import inspect
from agentready.render.generator import generate_project


def bash_path() -> str:
    git_bash = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Git/bin/bash.exe"
    found = (
        str(git_bash) if sys.platform == "win32" and git_bash.is_file() else shutil.which("bash")
    )
    if found is None:
        pytest.fail("Bash 4+ required for offline engine qualification")
    return found


# ``standalone``/``hybrid`` ids let CI run the two multi-minute engine suites as separate shards.
@pytest.mark.engine
@pytest.mark.slow
@pytest.mark.parametrize("components", [(), ("cloudformation",)], ids=("standalone", "hybrid"))
def test_generated_catalog_engine_and_defaults(tmp_path: Path, components: tuple[str, ...]) -> None:
    root = tmp_path / "catalog-example"
    generate_project(
        root, family="python" if components else "cloudformation", components=components
    )
    base = root / "infrastructure" if components else root
    assert (base / "stacks/storage/artifacts.yaml").is_file()
    assert inspect(root).healthy
    assert "stacks/storage/artifacts.yaml -" in (base / "stacks/catalog.conf").read_text()
    assert (
        "infrastructure/stacks/storage/artifacts.yaml"
        not in (base / "stacks/catalog.conf").read_text()
    )
    assert not (base / "templates/storage.yaml").exists()
    assert (base / "deployment/environments.conf").read_text().splitlines()[-1].startswith("#")
    pipeline = (root / "bitbucket-pipelines.yml").read_text()
    config = yaml.safe_load(pipeline)
    assert config["image"] == (
        "public.ecr.aws/aws-cli/aws-cli:2.37.10"
        "@sha256:3dacc5db57c923c4223e949795f538ecf1f2212b2b7d5a028b47b97f91564c0d"
    )
    assert config["clone"]["depth"] == 1
    assert "default" not in config["pipelines"]
    steps = config["definitions"]["steps"]
    validate = next(item["step"] for item in steps if item["step"]["name"].startswith("Validate"))
    assert "oidc" not in validate and "deployment" not in validate
    assert "@sha256:" in validate["image"] and validate["image"].startswith("python:")
    assert any("sha256sum --check" in line for line in validate["script"])
    assert any("cfn-lint==" in line for line in validate["script"])
    for item in steps:
        step = item["step"]
        if step.get("oidc"):  # deploy/OIDC steps install nothing and use the AWS CLI image
            assert "image" not in step
            text = " ".join(step["script"]).lower()
            for forbidden in ("python", "pip ", "uv ", "cfn-lint", "curl", "guard.tar.gz"):
                assert forbidden not in text
    pipelines = config["pipelines"]["branches"]
    dev = pipelines["dev"][1]["step"]
    assert pipelines["dev"][0]["step"] is not None and pipelines["dev"][0]["step"] == validate
    assert dev["oidc"] is True and dev["deployment"] == "dev"
    assert dev["script"] == ["bash scripts/deploy.sh"]
    cert = pipelines["cert"]
    assert cert[0]["step"] == validate and cert[0]["step"].get("trigger") != "manual"
    assert cert[1]["step"]["trigger"] == "manual"
    custom = config["pipelines"]["custom"]
    assert "--manual" in custom["deploy-dev-manual"][2]["step"]["script"][-1]
    assert custom["test-dev-oidc"][0]["step"]["script"] == ["bash scripts/deploy.sh --auth-only"]
    for path in (root / "scripts").glob("*.sh"):
        assert b"\r" not in path.read_bytes()
    assert "eol=lf" in (root / ".gitattributes").read_text()
    for script in ("cfn_lib.sh", "deploy.sh", "validate.sh", "bootstrap.sh"):
        result = subprocess.run(
            [bash_path(), "-n", str(root / "scripts" / script)], capture_output=True, text=True
        )
        assert result.returncode == 0, result.stderr
    for arguments, expected in [(("catalog",), 0), ((), 1), (("inspect", "sandbox"), 1)]:
        result = subprocess.run(
            [bash_path(), "scripts/deploy.sh", *arguments],
            cwd=root,
            capture_output=True,
            text=True,
        )
        assert result.returncode == expected, result.stderr
    result = subprocess.run(
        [bash_path(), str(base / "tests/engine/run.sh")],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Engine offline regression tests passed" in result.stdout
