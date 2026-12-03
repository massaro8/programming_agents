"""Guided init wizard: question flow, validation, navigation and summary (no rendering)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentready.render.next_steps import Validation, report
from agentready.render.options import build_options
from agentready.render.wizard import Cancelled, Given, Plan, describe, run_wizard


class Script:
    """Scripted answers; records prompts and printed text."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.output: list[str] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def say(self, text: str) -> None:
        self.output.append(text)

    @property
    def text(self) -> str:
        return "\n".join(self.output)


TARGET = Path("work") / "demo"


def _run(script: Script, given: Given | None = None) -> Plan:
    return run_wizard(TARGET, given or Given(), ask=script.ask, say=script.say)


def test_python_quick_start_is_three_answers_and_never_mentions_aws() -> None:
    script = Script("", "", "")
    plan = _run(script)
    assert plan == Plan(project_type="python", profile="minimal")
    assert len(script.prompts) == 3
    after_type = script.text.split("How much do you want")[1].split("SUMMARY")[0]
    assert "AWS" not in after_type and "Bitbucket" not in after_type
    assert not any("AWS" in prompt or "Bitbucket" in prompt for prompt in script.prompts)


def test_cloudformation_quick_start_asks_only_the_ci_provider() -> None:
    script = Script("2", "", "3", "")
    plan = _run(script)
    assert (plan.family, plan.components, plan.ci) == ("cloudformation", (), "none")
    assert plan.region is None and plan.workspace is None
    assert len(script.prompts) == 4
    assert not any("workspace" in prompt or "region" in prompt for prompt in script.prompts)
    assert "nothing deploys" in script.text


def test_advanced_hybrid_with_invalid_answers_reasked() -> None:
    script = Script(
        "9",
        "3",  # type: invalid, then Hybrid
        "2",  # advanced
        "4",
        "2",  # structure: invalid, then application
        "1",  # Bitbucket
        "Bad WS",
        "acme",  # workspace
        "maybe",
        "y",  # configure AWS now
        "europe",
        "eu-west-1",  # region
        "dev,dev-eu",
        "dev,prod=main",  # environments (overlap refused)
        "n",  # no preparation
        "",  # create
    )
    plan = _run(script)
    assert (plan.project_type, plan.profile, plan.workspace) == ("hybrid", "application", "acme")
    assert (plan.region, plan.environments) == ("eu-west-1", "dev,prod=main")
    text = script.text
    assert "Please type a number from 1 to 3" in text
    assert "invalid Bitbucket workspace 'Bad WS'" in text
    assert "invalid AWS region 'europe'" in text and "overlaps 'dev'" in text
    assert "infrastructure/stacks/bootstrap" not in text  # workspace configured: not pending


def test_flags_prefill_and_skip_questions() -> None:
    given = Given(
        project_type="cloudformation", ci="bitbucket", region="eu-west-1", environments="dev"
    )
    script = Script("2", "", "n", "")  # advanced, workspace later, no preparation, create
    plan = _run(script, given)
    assert (plan.region, plan.environments, plan.workspace) == ("eu-west-1", "dev", None)
    assert not any("What do you want to create" in line for line in script.output)
    assert not any("Configure AWS environments" in prompt for prompt in script.prompts)


def test_infrastructure_flags_hide_the_python_choice() -> None:
    script = Script("", "", "")
    plan = _run(script, Given(ci="none", allowed_types=("cloudformation", "hybrid")))
    assert plan.project_type == "cloudformation"
    assert "Python application (" not in script.text.split("How much")[0].split("\n")[1]


@pytest.mark.parametrize("answer", ("q", "Q", "quit"))
def test_q_cancels(answer: str) -> None:
    with pytest.raises(Cancelled):
        _run(Script("2", answer))


def test_eof_and_interrupt_cancel() -> None:
    with pytest.raises(Cancelled):
        _run(Script("2"))

    def interrupt(prompt: str) -> str:
        raise KeyboardInterrupt

    with pytest.raises(Cancelled):
        run_wizard(TARGET, Given(), ask=interrupt, say=lambda text: None)


def test_edit_goes_back_with_previous_answers_as_defaults() -> None:
    # first pass: CloudFormation, quick, GitHub; edit; accept every default; create
    script = Script("2", "", "2", "2", "", "", "", "")
    plan = _run(script)
    assert (plan.project_type, plan.ci) == ("cloudformation", "github")
    assert script.text.count("SUMMARY") == 2


def test_cancel_at_summary() -> None:
    with pytest.raises(Cancelled):
        _run(Script("", "", "3"))


def test_summary_separates_configured_not_needed_and_later() -> None:
    plan = Plan(project_type="cloudformation", ci="bitbucket", workspace="acme")
    text = describe(plan, TARGET)
    configured, rest = text.split("Configured now")[1].split("To complete later")
    assert "acme" in configured
    assert "AWS region and environments (deployment/environments.conf)" in rest
    assert "OIDC identity provider and IAM roles" in rest
    assert "files only; nothing is connected" in text
    github = describe(Plan(project_type="hybrid", ci="github"), TARGET)
    assert "infrastructure/deployment/environments.conf" in github
    assert "validates only" in github and "Bitbucket workspace and OIDC trust" in github
    python = describe(Plan(), TARGET)
    assert "no infrastructure in this project" in python and "CI provider:" not in python


def test_report_never_claims_external_verification(tmp_path: Path) -> None:
    root = tmp_path / "demo"
    (root / "stacks/bootstrap").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "stacks/catalog.conf").write_text("", encoding="utf-8")
    (root / "docs/START_HERE.md").write_text("", encoding="utf-8")
    options = build_options(ci="bitbucket", project_name="demo")
    text = report(
        root,
        project_type="cloudformation",
        profile=None,
        options=options,
        validation=Validation(doctor_healthy=True, bootstrapped=True),
    )
    assert "Stack catalog: stacks/catalog.conf" in text
    assert "deployment/environments.conf" not in text.split("PENDING")[0]  # absent: not listed
    assert "NOT CONFIGURED" in text and "NOT VERIFIED" in text and "NOT READY" in text
    assert "docs/START_HERE.md" in text
    python = report(
        root, project_type="python", profile="minimal", options=None, validation=Validation()
    )
    assert "AWS" not in python and "not checked" in python and "NOT RUN yet" in python


def test_switching_to_quick_start_resets_non_flag_answers() -> None:
    # advanced CloudFormation with workspace acme and AWS now; edit; quick start; create
    script = Script("2", "2", "1", "acme", "y", "eu-west-1", "dev", "n", "2", "", "1", "", "")
    plan = _run(script)
    assert (plan.advanced, plan.workspace, plan.region, plan.environments) == (
        False,
        None,
        None,
        None,
    )


def test_single_allowed_type_is_announced_not_asked() -> None:
    script = Script("", "", "")
    plan = _run(script, Given(allowed_types=("cloudformation",)))
    assert plan.project_type == "cloudformation"
    assert "from the command-line options" in script.text
    assert "What do you want to create?" not in script.text


@pytest.mark.parametrize(
    ("flags", "message"),
    (
        (["--family", "python", "--ci", "github"], "do not describe one project type"),
        (["--profile", "application", "--family", "cloudformation"], "one project type"),
        (["--aws-region", "eu-west-1"], "must be given together"),
    ),
)
def test_conflicting_flags_fail_before_any_question(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    message: str,
) -> None:
    from agentready.cli import main

    asked: list[str] = []
    monkeypatch.setattr("builtins.input", lambda prompt="": asked.append(prompt) or "")
    target = tmp_path / "demo-conflict"
    assert main(["init", str(target), "--guided", *flags]) == 1
    assert asked == [] and message in capsys.readouterr().err
    assert not target.exists()


def test_profile_flags_narrow_the_project_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from agentready.cli import main

    monkeypatch.setattr("builtins.input", lambda prompt="": "q")
    assert main(["init", str(tmp_path / "demo-app"), "--guided", "--profile", "service"]) == 1
    out = capsys.readouterr().out
    assert "stack catalog, policies" not in out and "Python application (default)" in out
    assert (
        main(["init", str(tmp_path / "demo-infra"), "--guided", "--profile", "infrastructure"]) == 1
    )
    assert "Project type: AWS CloudFormation infrastructure" in capsys.readouterr().out
