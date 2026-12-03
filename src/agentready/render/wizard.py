"""Guided `agentready init --guided`: progressive questions, a summary and explicit confirmation.

The wizard only collects and validates answers; it never writes files. Every question accepts
Enter for the shown default and ``q`` to cancel; an invalid answer is explained and asked again.
Flags given on the command line are kept and their questions skipped. Questions that do not
apply to the chosen project type are never asked (no AWS or CI questions for a Python
application, no Bitbucket questions without Bitbucket).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from agentready.render.options import (
    CI_CHOICES,
    OptionsError,
    build_options,
    namespace_for,
    parse_environments,
    validate_region,
    validate_workspace,
)

Ask = Callable[[str], str]
Say = Callable[[str], None]

PROJECT_TYPES: tuple[tuple[str, str, str], ...] = (
    ("python", "Python application", "a Python package with tests, checks and agent guidance"),
    (
        "cloudformation",
        "AWS CloudFormation infrastructure",
        "stack catalog, policies and a deployment engine; no application code",
    ),
    (
        "hybrid",
        "Python application + AWS CloudFormation infrastructure",
        "the Python application with infrastructure under infrastructure/",
    ),
)
STRUCTURES: tuple[tuple[str, str, str], ...] = (
    ("minimal", "minimal", "one package under src/, organise it as you like"),
    ("application", "application", "modules with domain/application layers and entry points"),
    ("service", "service", "application structure plus an adapter boundary for external systems"),
)
CI_LABELS = {
    "bitbucket": "Bitbucket Pipelines",
    "github": "GitHub Actions (validation only)",
    "none": "No CI",
}
CI_HELP = {
    "bitbucket": "checks every push and deploys to AWS with short-lived OIDC credentials"
    " (no stored AWS keys)",
    "github": "checks every push; cannot deploy (no GitHub deployment adapter)",
    "none": "no deployment pipeline; you validate locally and nothing deploys",
}


ADVANCED_HELP = {
    "python": "choose the Python structure and whether to prepare the project now",
    "cloudformation": "set the Bitbucket workspace and AWS environments now: the generator"
    " writes the environment file, pipeline and trust consistently",
    "hybrid": "choose the Python structure, Bitbucket workspace and AWS environments now",
}


class Cancelled(Exception):
    """The user cancelled the wizard; nothing has been written."""


@dataclass(frozen=True, slots=True)
class Given:
    """Choices already fixed by command-line flags (None: ask)."""

    project_type: str | None = None
    allowed_types: tuple[str, ...] = ("python", "cloudformation", "hybrid")
    profile: str | None = None
    ci: str | None = None
    workspace: str | None = None
    region: str | None = None
    environments: str | None = None
    bootstrap: bool = False


@dataclass(frozen=True, slots=True)
class Plan:
    """Validated wizard answers."""

    project_type: str = "python"
    advanced: bool = False
    profile: str = "minimal"
    ci: str = "bitbucket"
    workspace: str | None = None
    region: str | None = None
    environments: str | None = None
    bootstrap: bool = False

    @property
    def infrastructure(self) -> bool:
        return self.project_type in ("cloudformation", "hybrid")

    @property
    def family(self) -> str:
        return "cloudformation" if self.project_type == "cloudformation" else "python"

    @property
    def components(self) -> tuple[str, ...]:
        return ("cloudformation",) if self.project_type == "hybrid" else ()

    @property
    def structure_profile(self) -> str | None:
        return None if self.project_type == "cloudformation" else self.profile


class _Prompter:
    def __init__(self, ask: Ask, say: Say) -> None:
        self._ask, self._say = ask, say

    def say(self, text: str = "") -> None:
        self._say(text)

    def _read(self, prompt: str) -> str:
        try:
            answer = self._ask(prompt)
        except (EOFError, KeyboardInterrupt, OSError) as exc:  # OSError: stdin unavailable
            raise Cancelled from exc
        if answer.strip().lower() in ("q", "quit"):
            raise Cancelled
        return answer.strip()

    def choose(self, question: str, options: Sequence[tuple[str, str, str]], default: str) -> str:
        self.say(question)
        for number, (value, label, help_text) in enumerate(options, 1):
            marker = " (default)" if value == default else ""
            self.say(f"  {number}. {label}{marker}: {help_text}")
        values = [value for value, _, _ in options]
        while True:
            answer = self._read(f"Choose 1-{len(options)} [{values.index(default) + 1}]: ")
            if not answer:
                return default
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return values[int(answer) - 1]
            if answer.lower() in values:
                return answer.lower()
            self.say(f"  Please type a number from 1 to {len(options)}, or q to cancel.")

    def text(
        self,
        question: str,
        validate: Callable[[str], object],
        *,
        default: str | None = None,
        optional: bool = False,
    ) -> str | None:
        hint = f" [{default}]" if default else (" (Enter = set it later)" if optional else "")
        while True:
            answer = self._read(f"{question}{hint}: ") or (default or "")
            if not answer:
                if optional:
                    return None
                self.say("  An answer is required here (or q to cancel).")
                continue
            try:
                validate(answer)
            except OptionsError as exc:
                self.say(f"  {exc}. Try again, or q to cancel.")
                continue
            return answer

    def confirm(self, question: str, default: bool) -> bool:
        suffix = "[Y/n]" if default else "[y/N]"
        while True:
            answer = self._read(f"{question} {suffix}: ").lower()
            if not answer:
                return default
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False
            self.say("  Please answer y or n (or q to cancel).")


def _environments_validator(project_name: str) -> Callable[[str], object]:
    def validate(text: str) -> object:
        namespace_for(project_name)
        return parse_environments(text)

    return validate


def _ask_once(prompter: _Prompter, given: Given, plan: Plan, name: str) -> Plan:
    say = prompter.say
    types = tuple(entry for entry in PROJECT_TYPES if entry[0] in given.allowed_types)
    default_type = plan.project_type if plan.project_type in given.allowed_types else types[0][0]
    project_type = given.project_type
    if project_type is None and len(types) == 1:
        project_type = types[0][0]
        say(f"Project type: {types[0][1]} (from the command-line options)")
    elif project_type is None:
        project_type = prompter.choose("What do you want to create?", types, default_type)
    if project_type in ("cloudformation", "hybrid"):
        namespace_for(name)  # fails before more questions if the name cannot be a namespace
    say()
    advanced = (
        prompter.choose(
            "How much do you want to configure now?",
            (
                (
                    "quick",
                    "Quick start",
                    "safe defaults; external services are configured later (by hand)",
                ),
                ("advanced", "Advanced", ADVANCED_HELP[project_type]),
            ),
            "advanced" if plan.advanced else "quick",
        )
        == "advanced"
    )
    profile = given.profile or (plan.profile if advanced else "minimal")
    if project_type != "cloudformation" and advanced and given.profile is None:
        say()
        profile = prompter.choose("Python structure:", STRUCTURES, profile)
    ci = plan.ci
    workspace = plan.workspace if advanced else given.workspace
    region, environments = plan.region, plan.environments
    if project_type in ("cloudformation", "hybrid"):
        if given.ci is None:
            say()
            ci = prompter.choose(
                "Where should validation (and deployment) run?",
                tuple((value, CI_LABELS[value], CI_HELP[value]) for value in CI_CHOICES),
                ci,
            )
        else:
            ci = given.ci
        if ci != "bitbucket":
            workspace = None
        elif given.workspace is not None:
            workspace = given.workspace
        elif advanced:
            say()
            say("The Bitbucket workspace slug is the first part of your repository URL:")
            say("bitbucket.org/<workspace>/<repository>. It pins the OIDC trust to your workspace.")
            workspace = prompter.text(
                "Bitbucket workspace slug", validate_workspace, default=workspace, optional=True
            )
        if given.region is not None or given.environments is not None:
            region, environments = given.region, given.environments
        elif advanced:
            say()
            say("AWS environments map a Git branch to a deployment target (e.g. dev, prod).")
            say("Only names and the region are stored; account IDs and roles stay CI variables.")
            if prompter.confirm("Configure AWS environments now?", region is not None):
                region = prompter.text(
                    "AWS region (e.g. eu-west-1)", validate_region, default=region
                )
                say("Environments: comma separated name[=branch]. Each environment needs its own")
                say("branch; a push to that branch deploys there. Example: dev,prod=main.")
                environments = prompter.text(
                    "Environments (e.g. dev,prod=main)",
                    _environments_validator(name),
                    default=environments,
                )
            else:
                region = environments = None
        else:
            region = environments = None
    bootstrap = given.bootstrap or plan.bootstrap
    if advanced and not given.bootstrap:
        say()
        say("Preparation installs pinned tools with uv and runs the local validation")
        say("(a few minutes). You can also run it later: python scripts/project.py bootstrap")
        bootstrap = prompter.confirm("Prepare and validate the project now?", plan.bootstrap)
    elif not advanced:
        bootstrap = given.bootstrap
    return replace(
        plan,
        project_type=project_type,
        advanced=advanced,
        profile=profile,
        ci=ci,
        workspace=workspace,
        region=region,
        environments=environments,
        bootstrap=bootstrap,
    )


def describe(plan: Plan, target: Path) -> str:
    """The pre-generation summary: what is generated, configured, not needed, and pending."""
    name = target.name
    prefix = "infrastructure/" if plan.project_type == "hybrid" else ""
    label = dict((value, text) for value, text, _ in PROJECT_TYPES)[plan.project_type]
    lines = ["SUMMARY", f"  Directory:     {target}", f"  Project name:  {name}"]
    lines.append(f"  Project type:  {label}")
    if plan.structure_profile:
        lines.append(f"  Structure:     {plan.structure_profile}")
    if plan.infrastructure:
        lines.append(f"  Namespace:     {namespace_for(name)} (prefix of AWS stack and role names)")
        lines.append(f"  CI provider:   {CI_LABELS[plan.ci]} (files only; nothing is connected)")
    lines.append(f"  Preparation:   {'now (uv, local validation)' if plan.bootstrap else 'later'}")
    configured: list[str] = []
    not_needed: list[str] = []
    later: list[str] = []
    limits: list[str] = []
    if not plan.infrastructure:
        not_needed.append("AWS, CI provider and environments (no infrastructure in this project)")
    else:
        if plan.ci == "bitbucket":
            if plan.workspace:
                configured.append(f"Bitbucket workspace in the OIDC trust: {plan.workspace}")
            else:
                later.append(
                    f"Bitbucket workspace ({prefix}stacks/bootstrap/deployment-identities.yaml)"
                )
        else:
            not_needed.append("Bitbucket workspace and OIDC trust (no Bitbucket)")
        if plan.region and plan.environments:
            envs = ", ".join(
                f"{e.name} (branch {e.branch})" for e in parse_environments(plan.environments)
            )
            configured.append(f"AWS region {plan.region}; environments {envs}")
        else:
            later.append(f"AWS region and environments ({prefix}deployment/environments.conf)")
        if plan.ci == "bitbucket":
            later.append("AWS account: OIDC identity provider and IAM roles (scripts/bootstrap.sh)")
            later.append("Bitbucket: deployment environments, variables and the OIDC test pipeline")
        elif plan.ci == "github":
            limits.append("GitHub Actions validates only; deployment from GitHub is not supported.")
        else:
            limits.append("No CI provider: validation runs locally and nothing deploys.")
    if not plan.bootstrap:
        later.append("Local preparation and validation (python scripts/project.py bootstrap)")
    for title, items in (
        ("Configured now", configured),
        ("Not needed for this project", not_needed),
        ("To complete later (the generated guide lists every step)", later),
        ("Limitations", limits),
    ):
        if items:
            lines.append(title)
            lines.extend(f"  - {item}" for item in items)
    return "\n".join(lines)


def run_wizard(target: Path, given: Given, *, ask: Ask, say: Say) -> Plan:
    """Ask, summarise and confirm; raises Cancelled when the user quits (nothing is written)."""
    prompter = _Prompter(ask, say)
    name = target.name
    say("AgentReady guided setup")
    say(f"Creates the project in {target} (project name: {name}).")
    say("Nothing is written until you confirm the summary. Press Enter to accept the")
    say("[default]; type q at any question to cancel.")
    say("")
    plan = Plan(
        project_type=given.project_type or "python",
        profile=given.profile or "minimal",
        ci=given.ci or "bitbucket",
        workspace=given.workspace,
        region=given.region,
        environments=given.environments,
        bootstrap=given.bootstrap,
    )
    while True:
        plan = _ask_once(prompter, given, plan, name)
        if plan.infrastructure:  # final cross-field validation, same rules as the flags
            build_options(
                ci=plan.ci,
                workspace=plan.workspace,
                region=plan.region,
                environments=plan.environments,
                project_name=name,
            )
        say("")
        say(describe(plan, target))
        say("")
        choice = prompter.choose(
            "Create the project?",
            (
                ("create", "Create it", "write the files now"),
                ("edit", "Change answers", "go through the questions again"),
                ("cancel", "Cancel", "write nothing"),
            ),
            "create",
        )
        if choice == "create":
            return plan
        if choice == "cancel":
            raise Cancelled
        say("")
