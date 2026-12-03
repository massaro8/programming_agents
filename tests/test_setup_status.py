"""Offline setup status script of generated CloudFormation projects."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agentready.render.generator import generate_project
from agentready.render.options import build_options


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "scripts/setup_status.py", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def states(root: Path, *args: str) -> dict[str, str]:
    data = json.loads(run(root, "--format", "json", *args).stdout)
    return {entry["item"]: entry["state"] for entry in data["items"]}


def state_of(result: dict[str, str], prefix: str) -> str:
    return next(state for name, state in result.items() if name.startswith(prefix))


def files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if "__pycache__" not in p.parts}


def write_receipt(root: Path, prefix: str = "") -> None:
    infra = root / prefix.rstrip("/") if prefix else root
    inputs = [infra / "stacks/catalog.conf", infra / "deployment/environments.conf"]
    inputs += sorted((infra / "stacks").rglob("*.yaml"))
    lines = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n"
        for p in inputs
    ]
    (root / ".validation").mkdir(exist_ok=True)
    (root / ".validation/deploy-receipt.sha256").write_text(
        "".join(lines), encoding="ascii", newline="\n"
    )


@pytest.fixture(scope="module")
def fresh(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("fresh") / "cfn_fresh"
    generate_project(root, family="cloudformation")
    return root


@pytest.fixture
def project(fresh: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "cfn_fresh"
    shutil.copytree(fresh, copy)
    return copy


def test_fresh_bitbucket_project(fresh: Path) -> None:
    before = files(fresh)
    result = run(fresh)
    assert result.returncode == 0, result.stdout
    assert "FAILED" not in result.stdout.replace("FAILED=fix first", "")
    assert "NEXT:" in result.stdout and "Legend:" in result.stdout
    got = states(fresh)
    assert state_of(got, "project files") == "GENERATED"
    assert state_of(got, "local validation receipt") == "PENDING"
    assert state_of(got, "Bitbucket workspace") == "PENDING"
    assert state_of(got, "environments") == "PENDING"
    assert state_of(got, "AWS OIDC") == "PENDING"
    assert state_of(got, "OIDC authentication") == "PENDING"
    assert state_of(got, "first reviewed") == "PENDING"
    assert files(fresh) == before


def test_json_format_parses(fresh: Path) -> None:
    data = json.loads(run(fresh, "--format", "json").stdout)
    assert {"items", "next", "legend"} <= set(data)
    assert all(
        e["state"]
        in {
            "GENERATED",
            "CONFIGURED",
            "LOCALLY_VALIDATED",
            "EXTERNALLY_VERIFIED",
            "PENDING",
            "NOT_APPLICABLE",
            "FAILED",
        }
        for e in data["items"]
    )


def test_configured_environments_and_workspace(tmp_path: Path) -> None:
    root = tmp_path / "cfn_configured"
    options = build_options(
        ci="bitbucket",
        workspace="acme",
        region="eu-west-1",
        environments="dev,prod=main",
        project_name="cfn_configured",
    )
    generate_project(root, family="cloudformation", options=options)
    result = run(root)
    got = states(root)
    assert state_of(got, "environments") == "CONFIGURED"
    assert state_of(got, "Bitbucket workspace") == "CONFIGURED"
    assert "dev (eu-west-1)" in result.stdout and "test-dev-oidc" in result.stdout


def test_receipt_valid_then_edit_fails(project: Path) -> None:
    write_receipt(project)
    assert state_of(states(project), "local validation receipt") == "LOCALLY_VALIDATED"
    template = next((project / "stacks").rglob("artifacts.yaml"))
    template.write_text(template.read_text(encoding="utf-8") + "\n# edit\n", encoding="utf-8")
    result = run(project)
    assert result.returncode == 1
    assert state_of(states(project), "local validation receipt") == "FAILED"
    assert "run python scripts/project.py check again" in result.stdout


def test_receipt_missing_coverage_and_malformed(project: Path) -> None:
    receipt = project / ".validation/deploy-receipt.sha256"
    write_receipt(project)
    lines = receipt.read_text(encoding="ascii").splitlines(keepends=True)
    receipt.write_text("".join(x for x in lines if "artifacts.yaml" not in x), encoding="ascii")
    assert state_of(states(project), "local validation receipt") == "FAILED"
    receipt.write_text("garbage\n", encoding="ascii")
    assert run(project).returncode == 1


def test_github_has_no_deployment(tmp_path: Path) -> None:
    root = tmp_path / "cfn_github"
    generate_project(
        root, family="cloudformation", options=build_options(ci="github", project_name="cfn_github")
    )
    result = run(root)
    got = states(root)
    assert result.returncode == 0
    assert state_of(got, "CI deployment pipeline") == "NOT_APPLICABLE"
    assert state_of(got, "Bitbucket workspace") == "NOT_APPLICABLE"
    assert state_of(got, "AWS OIDC") == "NOT_APPLICABLE"
    assert state_of(got, "CI provider") == "GENERATED"


def test_hybrid_layout(tmp_path: Path) -> None:
    root = tmp_path / "hybrid_app"
    generate_project(root, family="python", components=("cloudformation",))
    got = states(root)
    assert state_of(got, "project files") == "GENERATED"
    assert state_of(got, "local validation receipt") == "PENDING"
    write_receipt(root, "infrastructure/")
    assert state_of(states(root), "local validation receipt") == "LOCALLY_VALIDATED"


def _fake_status(project: Path, *lines: str, code: int = 0) -> None:
    body = "".join(f"echo '{line}'\n" for line in lines)
    (project / "scripts/bootstrap.sh").write_text(
        f"#!/usr/bin/env bash\n{body}exit {code}\n", encoding="utf-8", newline="\n"
    )


PROVIDER_OK = "OK        IAM OIDC provider exists for api.bitbucket.org/x (reuse it)"
STACK_OK = "OK        bootstrap stack demo-dev-bootstrap: CREATE_COMPLETE"


def test_aws_mode_with_fake_bootstrap(project: Path) -> None:
    # Lines shaped like `bootstrap.sh status`; shell-local MANUAL hints do not block.
    _fake_status(
        project,
        "OK        operator credentials for the expected account (DEV_ACCOUNT)",
        PROVIDER_OK,
        "MANUAL    export BOOTSTRAP_OIDC_SUBJECT (see docs/START_HERE.md)",
        STACK_OK,
        "MANUAL    set deployment variable DEV_DEPLOYMENT_ROLE in the CI provider",
        "VERIFY    run the test-dev-oidc custom pipeline",
    )
    got = states(project, "--aws", "dev")
    assert state_of(got, "AWS OIDC") == "EXTERNALLY_VERIFIED"
    assert state_of(got, "CI deployment variables") == "PENDING"
    assert state_of(got, "OIDC authentication") == "PENDING"
    assert "2 local variable hint(s) not counted" in run(project, "--aws", "dev").stdout


def test_aws_mode_needs_aws_evidence(project: Path) -> None:
    # No provider/stack evidence (e.g. authentication failed): never verified.
    _fake_status(project, "ERROR: Operator authentication failed", code=1)
    assert state_of(states(project, "--aws", "dev"), "AWS OIDC") == "PENDING"
    _fake_status(project, "OK        operator credentials for 123456789012")
    out = run(project, "--aws", "dev")
    assert state_of(states(project, "--aws", "dev"), "AWS OIDC") == "PENDING"
    assert "123456789012" not in out.stdout
    _fake_status(project, PROVIDER_OK, "CREATE    bootstrap stack demo-dev-bootstrap missing")
    assert state_of(states(project, "--aws", "dev"), "AWS OIDC") == "PENDING"
    _fake_status(project, "BLOCKED   stack broken", code=1)
    assert run(project, "--aws", "dev").returncode == 1


def test_pipeline_environments_match_configuration(project: Path) -> None:
    assert state_of(states(project), "pipeline environments") == "GENERATED"
    conf = project / "deployment/environments.conf"
    row = (
        "sandbox sandbox SANDBOX_ACCOUNT eu-west-1 SANDBOX_DEPLOYMENT_ROLE SANDBOX_EXECUTION_ROLE x"
    )
    conf.write_text(conf.read_text(encoding="utf-8") + row + "\n", encoding="utf-8")
    result = run(project)
    assert result.returncode == 1 and "sandbox" in result.stdout
    assert state_of(states(project), "pipeline environments") == "FAILED"
    dev = "dev dev DEV_ACCOUNT eu-west-1 DEV_DEPLOYMENT_ROLE DEV_EXECUTION_ROLE x"
    conf.write_text(conf.read_text(encoding="utf-8").replace(row, dev), encoding="utf-8")
    assert state_of(states(project), "pipeline environments") == "CONFIGURED"


def test_hybrid_without_ci_after_detach_is_not_github(tmp_path: Path) -> None:
    root = tmp_path / "hybrid_none"
    generate_project(
        root,
        family="python",
        components=("cloudformation",),
        options=build_options(ci="none", project_name="hybrid_none"),
    )
    shutil.rmtree(root / ".agentready")  # what detach removes
    got = states(root)
    assert (root / ".github/workflows/ci.yml").is_file()  # the Python checks
    assert state_of(got, "CI provider") == "NOT_APPLICABLE"
    assert state_of(got, "pipeline environments") == "NOT_APPLICABLE"


def test_renamed_environment_keeps_the_sample_branch_guard(project: Path) -> None:
    # A user renames cert -> prod on branch main by hand (UAT): execute-reviewed would stop.
    pipeline = project / "bitbucket-pipelines.yml"
    text = (
        pipeline.read_text(encoding="utf-8")
        .replace("cert", "prod")
        .replace("    prod:", "    main:")
    )
    pipeline.write_text(text, encoding="utf-8")
    conf = project / "deployment/environments.conf"
    rows = (
        "dev dev DEV_ACCOUNT eu-west-1 DEV_DEPLOYMENT_ROLE DEV_EXECUTION_ROLE x\n"
        "main prod PROD_ACCOUNT eu-west-1 PROD_DEPLOYMENT_ROLE PROD_EXECUTION_ROLE x\n"
    )
    conf.write_text(conf.read_text(encoding="utf-8") + rows, encoding="utf-8")
    result = run(project)
    assert result.returncode == 1 and "branch == environment name" in result.stdout


def test_generated_branch_mapping_is_consistent(tmp_path: Path) -> None:
    root = tmp_path / "cfn_mapped"
    generate_project(
        root,
        family="cloudformation",
        options=build_options(
            workspace="acme",
            region="eu-west-1",
            environments="dev,prod=main",
            project_name="cfn_mapped",
        ),
    )
    assert state_of(states(root), "pipeline environments") == "CONFIGURED"
