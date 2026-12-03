"""Guided/non-interactive initialization options for the CloudFormation family."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import sys
import tomllib
from importlib import resources
from pathlib import Path

import pytest

from agentready.cli import main
from agentready.detach.service import detach_project
from agentready.doctor.inspector import inspect
from agentready.render import ci_provider
from agentready.render.generator import GeneratorError, generate_project
from agentready.render.options import (
    InitOptions,
    OptionsError,
    build_options,
    namespace_for,
    parse_environments,
)

pytestmark = pytest.mark.security

BITBUCKET = ("bitbucket-pipelines.yml", "deployment/bitbucket-pipelines.yml.example")
GITHUB = (".github/workflows/ci.yml",)
ENV_ARGS = ("--aws-region", "eu-west-1", "--environments")


def _template_file(name: str) -> str:
    return (
        resources.files("agentready.templates.cloudformation")
        .joinpath(f"template/{name}")
        .read_text(encoding="utf-8")
    )


def _init(tmp_path: Path, name: str, *args: str) -> Path:
    target = tmp_path / name
    assert main(["init", str(target), *args]) == 0
    return target


def _pipeline_check(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/pipeline_check.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def _healthy(root: Path) -> None:
    failed = [f for f in inspect(root).findings if f.status.value != "PASS"]
    assert not failed


@pytest.fixture(scope="module")
def bitbucket(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _init(
        tmp_path_factory.mktemp("g"),
        "demo-bb",
        "--family",
        "cloudformation",
        "--bitbucket-workspace",
        "acme-ws",
        *ENV_ARGS,
        "dev,cert=release/1.x,prod-eu",
    )


@pytest.fixture(scope="module")
def github(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _init(
        tmp_path_factory.mktemp("g"), "demo-gh", "--family", "cloudformation", "--ci", "github"
    )


@pytest.fixture(scope="module")
def none(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _init(
        tmp_path_factory.mktemp("g"), "demo-none", "--family", "cloudformation", "--ci", "none"
    )


@pytest.fixture(scope="module")
def default(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _init(tmp_path_factory.mktemp("g"), "demo-default", "--family", "cloudformation")


# --- validation -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    (
        {"region": "europe", "environments": "dev"},
        {"region": "eu-west-1", "environments": "Dev"},
        {"region": "eu-west-1", "environments": "dev=-x"},
        {"region": "eu-west-1", "environments": "dev,dev"},
        {"region": "eu-west-1", "environments": "dev=main,cert=main"},
        {"region": "eu-west-1", "environments": "dev,dev-eu"},
        {"region": "eu-west-1", "environments": "a,b,c,d,e,f,g"},
        {"region": "eu-west-1"},
        {"environments": "dev"},
        {"workspace": "Bad Slug"},
        {"ci": "github", "workspace": "acme"},
        {"ci": "none", "workspace": "acme"},
        {"ci": "gitlab"},
    ),
)
def test_invalid_options_are_rejected(kwargs: dict[str, str]) -> None:
    with pytest.raises(OptionsError):
        build_options(**kwargs)  # type: ignore[arg-type]


def test_namespace_and_environment_parsing() -> None:
    assert (
        namespace_for("my_very_long_project_name_for_aws_stacks") == "my-very-long-project-nam"[:24]
    )
    envs = parse_environments("dev, cert=main")
    assert [(e.name, e.branch, e.variable_prefix) for e in envs] == [
        ("dev", "dev", "DEV"),
        ("cert", "main", "CERT"),
    ]
    assert parse_environments("prod-eu")[0].variable_prefix == "PROD_EU"


@pytest.mark.parametrize(
    "argv",
    (
        ["--family", "cloudformation", "--aws-region", "xx", "--environments", "dev"],
        ["--family", "cloudformation", "--ci", "none", "--bitbucket-workspace", "acme"],
        ["--family", "cloudformation", "--environments", "dev,dev-eu", "--aws-region", "eu-west-1"],
        ["--ci", "none"],
        ["--bitbucket-workspace", "acme"],
        ["--aws-region", "eu-west-1", "--environments", "dev"],
    ),
)
def test_cli_rejects_bad_options_and_writes_nothing(
    tmp_path: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "demo-bad"
    assert main(["init", str(target), *argv]) == 1
    assert capsys.readouterr().err.startswith("error:")
    assert not target.exists()


def test_generator_rejects_options_for_plain_python(tmp_path: Path) -> None:
    with pytest.raises(GeneratorError):
        generate_project(tmp_path / "demo-py", options=InitOptions())
    assert not (tmp_path / "demo-py").exists()


# --- CI variants ----------------------------------------------------------------------------


def test_default_is_bitbucket_without_github_workflow(default: Path) -> None:
    assert all((default / path).is_file() for path in BITBUCKET)
    assert not (default / ".github").exists()
    assert (default / "bitbucket-pipelines.yml").read_text(encoding="utf-8") == _template_file(
        "bitbucket-pipelines.yml"
    )
    assert "REPLACE_WITH_WORKSPACE" in (
        default / "stacks/bootstrap/deployment-identities.yaml"
    ).read_text(encoding="utf-8")
    assert (default / "deployment/environments.conf").read_text(encoding="utf-8") == _template_file(
        "deployment/environments.conf"
    )
    manifest = tomllib.loads((default / ".agentready/manifest.toml").read_text(encoding="utf-8"))
    assert manifest["initialization"] == {
        "ci": "bitbucket",
        "environments": [],
        "workspace-configured": False,
    }
    _healthy(default)
    assert _pipeline_check(default).returncode == 0


def test_github_renders_only_the_validation_workflow(github: Path) -> None:
    assert (github / ".github/workflows/ci.yml").is_file()
    assert not any((github / path).exists() for path in BITBUCKET)
    assert "OIDC_BITBUCKET" not in "".join(
        p.name for p in (github / "docs").rglob("*") if p.is_file()
    )
    _healthy(github)
    assert "nothing to check" in _pipeline_check(github).stdout


def test_none_renders_no_ci_and_detach_still_works(none: Path, tmp_path: Path) -> None:
    assert not any((none / path).exists() for path in (*BITBUCKET, *GITHUB))
    manifest = (none / ".agentready/manifest.toml").read_text(encoding="utf-8")
    assert "bitbucket-pipelines" not in manifest and "workflows/ci.yml" not in manifest
    _healthy(none)
    copy = tmp_path / "detach-copy"
    shutil.copytree(none, copy)
    detach_project(copy)
    assert not (copy / ".agentready").exists()


# --- environments / workspace ---------------------------------------------------------------


def test_environments_render_conf_and_pipeline(bitbucket: Path) -> None:
    conf = (bitbucket / "deployment/environments.conf").read_text(encoding="utf-8").splitlines()
    assert conf[:2] == _template_file("deployment/environments.conf").splitlines()[:2]
    assert conf[2:] == [
        "dev dev DEV_ACCOUNT eu-west-1 DEV_DEPLOYMENT_ROLE DEV_EXECUTION_ROLE demo-bb",
        "release/1.x cert CERT_ACCOUNT eu-west-1 CERT_DEPLOYMENT_ROLE CERT_EXECUTION_ROLE demo-bb",
        "prod-eu prod-eu PROD_EU_ACCOUNT eu-west-1 PROD_EU_DEPLOYMENT_ROLE "
        "PROD_EU_EXECUTION_ROLE demo-bb",
    ]
    pipeline = (bitbucket / "bitbucket-pipelines.yml").read_text(encoding="utf-8")
    for name in ("dev", "cert", "prod-eu"):
        assert f"test-{name}-oidc:" in pipeline and f"execute-reviewed-{name}:" in pipeline
    assert "deploy-dev-manual:" in pipeline and "deploy-cert-manual:" not in pipeline
    assert pipeline.count("trigger: manual") == 2
    assert '"$BITBUCKET_BRANCH" = release/1.x' in pipeline
    assert "artifacts:" in pipeline
    result = _pipeline_check(bitbucket)
    assert result.returncode == 0, result.stdout + result.stderr
    _healthy(bitbucket)
    assert not re.search(r"\b\d{12}\b", "".join(conf))


def test_first_environment_branch_guard_in_manual_deploy(tmp_path: Path) -> None:
    root = _init(
        tmp_path,
        "demo-main",
        "--family",
        "cloudformation",
        *ENV_ARGS,
        "stage=main,live=live",
    )
    pipeline = (root / "bitbucket-pipelines.yml").read_text(encoding="utf-8")
    assert "Run deploy-stage-manual from main." in pipeline
    assert "deploy-dev-manual" not in pipeline
    assert _pipeline_check(root).returncode == 0


def test_default_environments_reproduce_the_template_pipeline() -> None:
    template = _template_file("bitbucket-pipelines.yml")
    block = ci_provider.pipelines_block(ci_provider.DEFAULT_ENVIRONMENTS)
    assert template.endswith("\n" + block)
    assert ci_provider.customize_pipeline(template, ci_provider.DEFAULT_ENVIRONMENTS) == template


def test_workspace_replaces_placeholder(bitbucket: Path) -> None:
    text = (bitbucket / "stacks/bootstrap/deployment-identities.yaml").read_text(encoding="utf-8")
    assert "REPLACE_WITH_WORKSPACE" not in text
    assert "workspaces/acme-ws/pipelines-config" in text
    manifest = tomllib.loads((bitbucket / ".agentready/manifest.toml").read_text(encoding="utf-8"))
    assert manifest["initialization"] == {
        "ci": "bitbucket",
        "environments": ["dev", "cert", "prod-eu"],
        "region": "eu-west-1",
        "workspace-configured": True,
    }


# --- guided mode (CLI level; question logic is unit-tested in test_wizard.py) ---------------


def _scripted(monkeypatch: pytest.MonkeyPatch, *answers: str) -> list[str]:
    queue, prompts = list(answers), []

    def ask(prompt: str = "") -> str:
        prompts.append(prompt)
        if not queue:
            raise EOFError
        return queue.pop(0)

    monkeypatch.setattr("builtins.input", ask)
    return prompts


def test_guided_without_answers_cancels_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    _scripted(monkeypatch)
    target = tmp_path / "demo-eof"
    assert main(["init", str(target), "--guided"]) == 1
    assert "Cancelled: nothing was written." in capsys.readouterr().err
    assert not target.exists()


def test_guided_non_empty_target_fails_before_questions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "demo-full"
    target.mkdir()
    (target / "keep.txt").write_text("x", encoding="utf-8")
    prompts = _scripted(monkeypatch, "")
    assert main(["init", str(target), "--guided"]) == 1
    assert prompts == [] and "must be empty" in capsys.readouterr().err
    assert sorted(p.name for p in target.iterdir()) == ["keep.txt"]


def test_guided_cloudformation_advanced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # type 2, advanced, Bitbucket, workspace, AWS now, region, environments, no preparation, create
    _scripted(monkeypatch, "2", "2", "1", "acme", "y", "eu-west-1", "dev", "n", "")
    target = tmp_path / "demo-guided"
    assert main(["init", str(target), "--guided"]) == 0
    out = capsys.readouterr().out
    conf = (target / "deployment/environments.conf").read_text(encoding="utf-8")
    assert conf.splitlines()[-1].startswith("dev dev DEV_ACCOUNT eu-west-1")
    assert "REPLACE_WITH_WORKSPACE" not in (
        target / "stacks/bootstrap/deployment-identities.yaml"
    ).read_text(encoding="utf-8")
    sections = (
        "SUMMARY",
        "PROJECT CREATED",
        "GENERATED COMPONENTS",
        "VALIDATION RESULTS",
        "PENDING CONFIGURATION",
        "NEXT RECOMMENDED ACTION",
        "DOCUMENTATION ENTRYPOINT",
    )
    assert all(title in out for title in sections)
    assert "Repository structure (agentready doctor): PASSED" in out
    assert "OIDC authentication: NOT VERIFIED" in out and "NOT READY" in out


def test_guided_python_asks_nothing_about_aws_or_ci(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prompts = _scripted(monkeypatch, "", "", "")
    target = tmp_path / "demo-py"
    assert main(["init", str(target), "--guided"]) == 0
    out = capsys.readouterr().out
    assert len(prompts) == 3
    assert "AWS environments" not in out.split("SUMMARY")[0] and "Bitbucket" not in out
    assert not (target / "stacks").exists() and (target / "README.md").is_file()


# --- next steps (non-interactive output) ----------------------------------------------------


_PATH = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)+[\w.-]+\.(?:sh|py|md|yaml|yml|conf)|[\w-]+\.(?:yml|md))"
)


@pytest.mark.parametrize("ci", ("bitbucket", "github", "none"))
def test_report_mentions_only_existing_paths(
    ci: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / f"demo-{ci}"
    assert main(["init", str(root), "--family", "cloudformation", "--ci", ci]) == 0
    text = capsys.readouterr().out
    for path in _PATH.findall(text):
        assert (root / path).exists(), path
    assert ("test-<env>-oidc" in text) == (ci == "bitbucket")
    assert ("NOT SUPPORTED" in text) == (ci != "bitbucket")
    assert "VERIFIED" not in text.replace("NOT VERIFIED", "")
    assert "Repository structure: not checked" in text  # non-interactive runs stay fast


def test_init_prints_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _init(tmp_path, "demo-out", "--family", "cloudformation", "--ci", "github")
    out = capsys.readouterr().out
    assert "Created project at" in out and "CI provider: GitHub Actions (validation only)" in out
    assert "Bitbucket" not in out


# --- Hybrid ---------------------------------------------------------------------------------


def test_hybrid_ci_none_keeps_python_ci(tmp_path: Path) -> None:
    root = _init(tmp_path, "demo-hy-none", "--with", "cloudformation", "--ci", "none")
    assert (root / ".github/workflows/ci.yml").is_file()
    assert not (root / "bitbucket-pipelines.yml").exists()
    assert not (root / "infrastructure/deployment/bitbucket-pipelines.yml.example").exists()
    assert (root / "infrastructure/deployment/environments.conf").is_file()
    manifest = (root / ".agentready/manifest.toml").read_text(encoding="utf-8")
    assert "bitbucket-pipelines" not in manifest and 'ci = "none"' in manifest
    _healthy(root)


def test_hybrid_environments_and_workspace(tmp_path: Path) -> None:
    root = _init(
        tmp_path,
        "demo-hy-env",
        "--with",
        "cloudformation",
        "--bitbucket-workspace",
        "acme",
        *ENV_ARGS,
        "dev,cert",
    )
    conf = (root / "infrastructure/deployment/environments.conf").read_text(encoding="utf-8")
    assert "cert cert CERT_ACCOUNT eu-west-1" in conf
    identities = root / "infrastructure/stacks/bootstrap/deployment-identities.yaml"
    assert "REPLACE_WITH_WORKSPACE" not in identities.read_text(encoding="utf-8")
    assert "uv sync --locked" in (root / "bitbucket-pipelines.yml").read_text(encoding="utf-8")
    assert _pipeline_check(root).returncode == 0
    _healthy(root)


def test_hybrid_rejects_conflicting_options(tmp_path: Path) -> None:
    assert (
        main(["init", str(tmp_path / "demo-x"), "--with", "cloudformation", "--aws-region", "x"])
        == 1
    )
    assert not (tmp_path / "demo-x").exists()
