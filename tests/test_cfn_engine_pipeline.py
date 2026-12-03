"""Change-set query pinning and Bitbucket pipeline lint for the CloudFormation engine."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

import agentready
from agentready.render.generator import generate_project

pytestmark = pytest.mark.security

TEMPLATE = Path(agentready.__file__).parent / "templates/cloudformation/template"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def query() -> ModuleType:
    return load(TEMPLATE / "tests/engine/changeset_query.py", "changeset_query")


@pytest.fixture(scope="module")
def lint() -> ModuleType:
    return load(TEMPLATE / "scripts/pipeline_check.py", "pipeline_check")


def test_engine_queries_are_pinned_to_the_fake(query: ModuleType) -> None:
    """Every describe-change-set query in inspect_change_set must be evaluable by the simulator."""
    library = (TEMPLATE / "scripts/cfn_lib.sh").read_text(encoding="utf-8")
    body = library.split("inspect_change_set() {", 1)[1]
    used = re.findall(r"--query (?:'([^']+)'|\"([^\"]+)\")", body)
    queries = [single or double for single, double in used]
    assert len(queries) == 2
    assert set(queries) == set(query.SUPPORTED)


def test_changeset_fixtures_are_realistic_and_evaluate_like_the_cli(query: ModuleType) -> None:
    directory = TEMPLATE / "tests/engine/changesets"
    fixtures = {path.stem: json.loads(path.read_text("utf-8")) for path in directory.glob("*.json")}
    assert len(fixtures) >= 13
    for document in fixtures.values():
        assert {"ChangeSetName", "ChangeSetId", "StackId", "StackName", "Changes"} <= set(document)
    assert query.evaluate(fixtures["add-only"], query.ROWS_QUERY).splitlines()[0] == (
        "Add\tArtifacts\tAWS::S3::Bucket\tNone"
    )
    assert query.evaluate(fixtures["modify-replacement-false"], query.ROWS_QUERY) == (
        "Modify\tArtifacts\tAWS::S3::Bucket\tFalse"
    )
    assert query.evaluate(fixtures["modify-replacement-absent"], query.ROWS_QUERY).endswith("None")
    assert query.evaluate(fixtures["non-resource-change"], query.UNSUPPORTED_QUERY) == "1"
    assert query.evaluate(fixtures["nested-stack-modify"], query.UNSUPPORTED_QUERY) == "1"
    assert query.evaluate(fixtures["add-only"], query.UNSUPPORTED_QUERY) == "0"
    assert query.evaluate(fixtures["last-change-is-remove"], query.ROWS_QUERY).endswith("None")
    with pytest.raises(KeyError):
        query.evaluate(fixtures["add-only"], "Changes[].Type")


DEPLOY_IMAGE = (
    "public.ecr.aws/aws-cli/aws-cli:2.37.10"
    "@sha256:3dacc5db57c923c4223e949795f538ecf1f2212b2b7d5a028b47b97f91564c0d"
)
BASE = (
    "\nimage: "
    + DEPLOY_IMAGE
    + """
definitions:
  steps:
    - step: &validate
        name: Validate
        image: python:3.12.12-bookworm@sha256:{digest}
        script:
          - python -m pip install cfn-lint==1.57.2
          - python scripts/project.py check
        artifacts:
          - .validation/**
    - step: &deploy
        name: Deploy
        oidc: true
        script:
          - bash scripts/deploy.sh
pipelines:
{pipelines}
"""
)
DIGEST = "0" * 64


def run_lint(lint: ModuleType, pipelines: str, extra: str = "") -> list[str]:
    text = BASE.format(digest=DIGEST, pipelines=pipelines) + extra
    return lint.check(yaml.safe_load(text))


def ids(errors: list[str]) -> set[str]:
    return {line.split(": ")[1] for line in errors}


GOOD = """  branches:
    dev:
      - step: *validate
      - step:
          <<: *deploy
          deployment: dev
"""


def test_rt_ci_baseline_passes(lint: ModuleType) -> None:
    assert run_lint(lint, GOOD) == []


def test_rt_ci_01_manual_first_step_fails(lint: ModuleType) -> None:
    manual = """  branches:
    cert:
      - step:
          <<: *deploy
          deployment: cert
          trigger: manual
"""
    assert "CI-01" in ids(run_lint(lint, manual))
    custom = """  custom:
    run:
      - variables:
          - name: X
      - step: *validate
      - step:
          <<: *deploy
          deployment: dev
"""
    assert run_lint(lint, custom) == []
    custom_manual = custom.replace(
        "- step: *validate", "- step:\n          <<: *validate\n          trigger: manual", 1
    )
    assert "CI-01" in ids(run_lint(lint, custom_manual))


def test_rt_ci_02_deploy_needs_oidc_and_deployment(lint: ModuleType) -> None:
    missing = """  branches:
    dev:
      - step: *validate
      - step:
          name: Deploy without environment
          oidc: true
          script:
            - bash scripts/deploy.sh
"""
    assert "CI-02" in ids(run_lint(lint, missing))
    no_oidc = missing.replace("oidc: true", "deployment: dev")
    assert "CI-02" in ids(run_lint(lint, no_oidc))
    keys = run_lint(lint, GOOD, "variables:\n  - name: AWS_ACCESS_KEY_ID\n")
    assert "CI-02" in ids(keys)


def test_rt_ci_03_oidc_installers_and_unpinned_images_fail(lint: ModuleType) -> None:
    installer = """  branches:
    dev:
      - step: *validate
      - step:
          <<: *deploy
          deployment: dev
          script:
            - pip install awscli
            - bash scripts/deploy.sh
"""
    assert "CI-03" in ids(run_lint(lint, installer))
    for image in ("python:latest", "python", "python:3.12"):
        unpinned = GOOD.replace(
            "<<: *deploy\n          deployment: dev",
            f"<<: *deploy\n          deployment: dev\n          image: {image}",
        )
        assert "CI-03" in ids(run_lint(lint, unpinned)), image
    tool_image = BASE.format(digest=DIGEST, pipelines=GOOD).replace(
        "python:3.12.12-bookworm@sha256:" + DIGEST, "python:3.12.12"
    )
    assert "CI-03" in ids(lint.check(yaml.safe_load(tool_image)))


def test_rt_ci_04_custom_explicit_forms_need_a_branch_check(lint: ModuleType) -> None:
    template = """  custom:
    execute:
      - step: *validate
      - step:
          name: Execute
          oidc: true
          deployment: dev
          script:
{guard}            - bash scripts/deploy.sh execute dev "$ARN" --authorize-execution "$ARN"
"""
    unguarded = template.format(guard="")
    assert "CI-04" in ids(run_lint(lint, unguarded))
    guard = "            - '[ \"$BITBUCKET_BRANCH\" = dev ] || exit 1'\n"
    assert run_lint(lint, template.format(guard=guard)) == []
    alias = unguarded.replace('execute dev "$ARN" --authorize-execution "$ARN"', '--manual "$S"')
    assert run_lint(lint, alias) == []


def test_rt_ci_06_deploy_needs_prior_validation(lint: ModuleType) -> None:
    unvalidated = """  branches:
    dev:
      - step:
          <<: *deploy
          deployment: dev
"""
    assert "CI-06" in ids(run_lint(lint, unvalidated))
    wrong_order = """  branches:
    dev:
      - step:
          <<: *deploy
          deployment: dev
      - step: *validate
"""
    assert "CI-06" in ids(run_lint(lint, wrong_order))
    read_only = """  custom:
    test:
      - step:
          name: Test OIDC
          oidc: true
          deployment: dev
          script:
            - bash scripts/deploy.sh --auth-only
"""
    assert run_lint(lint, read_only) == []


def test_pipeline_check_cli_reports_and_skips(lint: ModuleType, tmp_path: Path) -> None:
    script = TEMPLATE / "scripts/pipeline_check.py"
    missing = subprocess.run(
        [sys.executable, str(script), str(tmp_path / "absent.yml")], capture_output=True, text=True
    )
    assert missing.returncode == 0 and "nothing to check" in missing.stdout
    bad = tmp_path / "bad.yml"
    bad.write_text(
        BASE.format(digest=DIGEST, pipelines="  branches:\n    dev:\n      - step: *deploy\n"),
        encoding="utf-8",
    )
    result = subprocess.run([sys.executable, str(script), str(bad)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "pipeline_check: CI-02: branches/dev/0:" in result.stdout


@pytest.mark.parametrize("components", [(), ("cloudformation",)])
def test_generated_pipeline_passes_pipeline_check(
    tmp_path: Path, components: tuple[str, ...]
) -> None:
    root = tmp_path / "generated"
    generate_project(
        root, family="python" if components else "cloudformation", components=components
    )
    script = root / "scripts/pipeline_check.py"
    assert script.is_file()
    result = subprocess.run(
        [sys.executable, str(script)], cwd=root, capture_output=True, text=True, encoding="utf-8"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    config = yaml.safe_load((root / "bitbucket-pipelines.yml").read_text(encoding="utf-8"))
    for name in ("dev", "cert"):
        steps = config["pipelines"]["branches"][name]
        assert steps[0]["step"].get("trigger") != "manual"
        assert "oidc" not in steps[0]["step"] and "deployment" not in steps[0]["step"]


def dev_pipeline(*blocks: str) -> str:
    return "  branches:\n    dev:\n" + "".join(blocks)


DEPLOY_STEP = """      - step:
          <<: *deploy
          deployment: dev
"""


def test_rt_ci_06_parallel_validation_does_not_precede_deploy(lint: ModuleType) -> None:
    parallel = dev_pipeline(
        """      - parallel:
          - step: *validate
          - step:
              <<: *deploy
              deployment: dev
"""
    )
    assert "CI-06" in ids(run_lint(lint, parallel))


def test_rt_ci_06_validation_must_be_plain_and_unconditional(lint: ModuleType) -> None:
    def validation(script: str, extra: str = "") -> str:
        return dev_pipeline(
            f"      - step:\n          name: v\n{extra}          artifacts: [.validation/**]\n"
            f"          script:\n{script}",
            DEPLOY_STEP,
        )

    condition = (
        "          condition:\n            changesets:\n              includePaths: [x/**]\n"
    )
    cases = {
        "condition": validation("            - python scripts/project.py check\n", condition),
        "echo": validation('            - echo "skip scripts/project.py check"\n'),
        "or-true": validation("            - python scripts/project.py check || true\n"),
        "semicolon": validation("            - python scripts/project.py check; true\n"),
        "after-script": validation(
            '            - "true"\n          after-script:\n            - python scripts/project.py check\n'  # noqa: E501
        ),
        "oidc": validation(
            "            - python scripts/project.py check\n", "          oidc: true\n"
        ),
    }
    for label, text in cases.items():
        assert "CI-06" in ids(run_lint(lint, text)), label
    for command in ("python3 scripts/project.py check", "bash scripts/validate.sh"):
        assert run_lint(lint, validation(f"            - {command}\n")) == [], command


def test_rt_ci_06_oidc_steps_with_unrecognised_commands_are_deploying(lint: ModuleType) -> None:
    for script in (
        "cd scripts && bash ./deploy.sh",
        "aws cloudformation deploy --stack-name x --template-file a.yaml",
    ):
        text = dev_pipeline(
            f"      - step:\n          name: d\n          oidc: true\n          deployment: dev\n"
            f"          script:\n            - {script}\n"
        )
        assert "CI-06" in ids(run_lint(lint, text)), script


def test_rt_ci_06_pipes_and_imports_cannot_be_verified(lint: ModuleType) -> None:
    pipe = dev_pipeline(
        "      - step:\n          name: d\n          oidc: true\n          deployment: dev\n"
        "          script:\n            - pipe: atlassian/aws-cloudformation-deploy:0.20.0\n"
        "              variables: {STACK_NAME: x}\n"
    )
    assert any("pipe:" in line for line in run_lint(lint, pipe))
    imported = "  branches:\n    dev:\n      import: shared:main:deploy-all\n"
    assert any("imported" in line for line in run_lint(lint, imported))


def test_rt_ci_01_manual_parallel_or_stage_first_fails(lint: ModuleType) -> None:
    parallel = dev_pipeline(
        "      - parallel:\n          - step:\n              <<: *validate\n              trigger: manual\n",  # noqa: E501
        DEPLOY_STEP,
    )
    assert "CI-01" in ids(run_lint(lint, parallel))
    stage = dev_pipeline(
        "      - stage:\n          trigger: manual\n          steps:\n            - step: *validate\n",  # noqa: E501
        DEPLOY_STEP,
    )
    assert "CI-01" in ids(run_lint(lint, stage))


def test_rt_ci_02_stage_deployment_is_inherited(lint: ModuleType) -> None:
    stage = dev_pipeline(
        "      - step: *validate\n      - stage:\n          deployment: dev\n          steps:\n"
        "            - step: *deploy\n"
    )
    assert run_lint(lint, stage) == []


def test_rt_ci_04_requires_a_real_comparison(lint: ModuleType) -> None:
    template = """  custom:
    execute:
      - step: *validate
      - step:
          name: Execute
          oidc: true
          deployment: dev
          script:
            - {guard}
            - bash scripts/deploy.sh execute dev "$ARN" --authorize-execution "$ARN"
"""
    assert "CI-04" in ids(run_lint(lint, template.format(guard='echo "$BITBUCKET_BRANCH"')))
    for guard in (
        "'[[ \"$BITBUCKET_BRANCH\" == dev ]] || exit 1'",
        "'case \"$BITBUCKET_BRANCH\" in dev) ;; *) exit 1;; esac'",
    ):
        assert run_lint(lint, template.format(guard=guard)) == [], guard


def test_rt_ci_07_bootstrap_in_any_pipeline_fails(lint: ModuleType) -> None:
    boot = dev_pipeline(
        "      - step: *validate\n      - step:\n          name: b\n          oidc: true\n"
        "          deployment: dev\n          script:\n            - cd scripts && ./bootstrap.sh apply\n"  # noqa: E501
    )
    assert "CI-07" in ids(run_lint(lint, boot))


def test_rt_ci_08_validation_publishes_receipt(lint: ModuleType) -> None:
    """deploy.sh needs the receipt written by the validation step (CI-08)."""
    text = BASE.replace("        artifacts:\n          - .validation/**\n", "")
    errors = lint.check(yaml.safe_load(text.format(digest=DIGEST, pipelines=GOOD)))
    assert "CI-08" in ids(errors)
    read_only = """  custom:
    check:
      - step: *validate
"""
    assert "CI-08" not in ids(
        lint.check(yaml.safe_load(text.format(digest=DIGEST, pipelines=read_only)))
    )
