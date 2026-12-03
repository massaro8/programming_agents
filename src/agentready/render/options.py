"""Validated, prompt-able initialization options for the CloudFormation family."""

from __future__ import annotations

import re
from dataclasses import dataclass

CI_CHOICES = ("bitbucket", "github", "none")
MAX_ENVIRONMENTS = 6
_WORKSPACE_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,61}\Z")
_REGION_RE = re.compile(r"[a-z]{2}(-[a-z]+)+-[0-9]+\Z")
_ENV_RE = re.compile(r"[a-z][a-z0-9-]*\Z")
_BRANCH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_.-]*\Z")
_NAMESPACE_RE = re.compile(r"[a-z][a-z0-9-]*\Z")


class OptionsError(ValueError):
    """A user-correctable initialization option error."""


@dataclass(frozen=True, slots=True)
class Environment:
    """One deployment environment mapped to its Git branch."""

    name: str
    branch: str

    @property
    def variable_prefix(self) -> str:
        return self.name.upper().replace("-", "_")


@dataclass(frozen=True, slots=True)
class InitOptions:
    """Validated choices for CI provider, Bitbucket workspace, region and environments."""

    ci: str = "bitbucket"
    bitbucket_workspace: str | None = None
    aws_region: str | None = None
    environments: tuple[Environment, ...] = ()

    @property
    def workspace_configured(self) -> bool:
        return self.bitbucket_workspace is not None

    @property
    def environments_configured(self) -> bool:
        return bool(self.environments)


def namespace_for(project_name: str) -> str:
    """Resource namespace: project name with underscores as hyphens, at most 24 characters."""
    namespace = project_name.replace("_", "-")[:24]
    if not _NAMESPACE_RE.fullmatch(namespace):
        raise OptionsError(f"project name does not produce a valid namespace: {namespace!r}")
    return namespace


def validate_workspace(slug: str) -> str:
    """A Bitbucket workspace ID (the first segment of bitbucket.org/<workspace>/<repo>)."""
    if not _WORKSPACE_RE.fullmatch(slug):
        raise OptionsError(
            f"invalid Bitbucket workspace {slug!r}: use the lowercase ID from the repository URL "
            "(letters, digits, '-' and '_')"
        )
    return slug


def validate_region(region: str) -> str:
    """An AWS region code such as eu-west-1."""
    if not _REGION_RE.fullmatch(region):
        raise OptionsError(f"invalid AWS region {region!r}: use a region code such as eu-west-1")
    return region


def parse_environments(text: str) -> tuple[Environment, ...]:
    """Parse comma separated `name[=branch]` items."""
    items = [item.strip() for item in text.split(",")]
    if not text.strip() or any(not item for item in items):
        raise OptionsError(
            "environments must be a comma separated list of name[=branch] with no empty item, "
            "for example dev,prod=main"
        )
    if len(items) > MAX_ENVIRONMENTS:
        raise OptionsError(f"at most {MAX_ENVIRONMENTS} environments are supported")
    environments: list[Environment] = []
    for item in items:
        name, separator, branch = item.partition("=")
        branch = branch if separator else name
        if not _ENV_RE.fullmatch(name) or len(name) > 24:
            raise OptionsError(
                f"invalid environment name {name!r}: start with a lowercase letter, then use "
                "lowercase letters, digits or '-' (at most 24 characters)"
            )
        if not _BRANCH_RE.fullmatch(branch):
            raise OptionsError(f"invalid branch {branch!r}: use ^[A-Za-z0-9][A-Za-z0-9/_.-]*$")
        environments.append(Environment(name, branch))
    names = [e.name for e in environments]
    branches = [e.branch for e in environments]
    if len(set(names)) != len(names):
        raise OptionsError("environment names must be unique")
    if len(set(branches)) != len(branches):
        raise OptionsError(
            "each environment needs its own branch (a push to a branch deploys to exactly one "
            "environment), for example dev,prod=main"
        )
    for first in names:
        for second in names:
            if first != second and second.startswith(f"{first}-"):
                raise OptionsError(
                    f"environment {second!r} overlaps {first!r}: stack names "
                    f"'<namespace>-{first}-' would prefix '<namespace>-{second}-'"
                )
    return tuple(environments)


def build_options(
    *,
    ci: str | None = None,
    workspace: str | None = None,
    region: str | None = None,
    environments: str | None = None,
    project_name: str = "project",
) -> InitOptions:
    """Validate raw option values; raises OptionsError before anything is written."""
    chosen_ci = ci or "bitbucket"
    if chosen_ci not in CI_CHOICES:
        raise OptionsError(f"--ci must be one of: {', '.join(CI_CHOICES)}")
    if workspace is not None:
        if chosen_ci != "bitbucket":
            raise OptionsError("--bitbucket-workspace requires --ci bitbucket")
        validate_workspace(workspace)
    if (region is None) != (environments is None):
        raise OptionsError("--aws-region and --environments must be given together")
    parsed: tuple[Environment, ...] = ()
    if region is not None and environments is not None:
        validate_region(region)
        parsed = parse_environments(environments)
        namespace_for(project_name)
    return InitOptions(chosen_ci, workspace, region, parsed)
