"""Apply guided-initialization choices to the rendered CloudFormation assets."""

from __future__ import annotations

import re
from pathlib import Path

from agentready.render.options import Environment, InitOptions, namespace_for

WORKSPACE_PLACEHOLDER = "REPLACE_WITH_WORKSPACE"
BITBUCKET_FILES = (
    "bitbucket-pipelines.yml",
    "deployment/bitbucket-pipelines.yml.example",
    "docs/infrastructure/OIDC_BITBUCKET.md",
)
GITHUB_FILES = (".github/workflows/ci.yml",)
DEFAULT_ENVIRONMENTS = (Environment("dev", "dev"), Environment("cert", "cert"))
_YAML_WORDS = frozenset({"true", "false", "yes", "no", "on", "off", "null", "y", "n", "~"})
_PLAIN_KEY = re.compile(r"[A-Za-z][A-Za-z0-9/_.-]*\Z")
_MANUAL_GUARD = (
    '          - \'[ "$BITBUCKET_BRANCH" = dev ] || '
    '{ echo "Run deploy-dev-manual from dev." >&2; exit 1; }\'\n'
)


def excluded_files(ci: str, *, hybrid: bool) -> tuple[str, ...]:
    """Template-relative CI-provider files that this choice does not render."""
    if ci == "bitbucket":
        return GITHUB_FILES if not hybrid else ()
    if ci == "github":
        return BITBUCKET_FILES
    return (*BITBUCKET_FILES, *(GITHUB_FILES if not hybrid else ()))


def _key(value: str) -> str:
    if _PLAIN_KEY.fullmatch(value) and value.lower() not in _YAML_WORDS:
        return value
    return f'"{value}"'


def pipelines_block(environments: tuple[Environment, ...]) -> str:
    """The `pipelines:` section for these environments (default dev/cert equals the template)."""
    first = environments[0]
    lines = ["pipelines:", "  branches:"]
    for index, env in enumerate(environments):
        lines += [f"    {_key(env.branch)}:"]
        if index:
            lines += [
                "      # The automatic validation step is first, so the manual deployment is "
                "never the first step."
            ]
        lines += [
            "      - step: *validate",
            "      - step:",
            "          <<: *deploy",
            f"          deployment: {_key(env.name)}",
        ]
        if index:
            lines += ["          trigger: manual"]
    lines += [
        "  custom:",
        "    # Edit the choices to your registered manual stacks; the sample starts disabled/auto.",
        f"    deploy-{first.name}-manual:",
        "      - variables:",
        "          - name: MANUAL_STACKS",
        "            default: artifact-storage",
        "            allowed-values:",
        "              - artifact-storage",
        "      - step: *validate",
        "      - step:",
        "          <<: *deploy-manual",
        f"          deployment: {_key(first.name)}",
    ]
    for env in environments:
        lines += [
            f"    test-{env.name}-oidc:",
            "      - step:",
            "          <<: *test-oidc",
            f"          deployment: {_key(env.name)}",
        ]
    for env in environments:
        lines += [
            f"    execute-reviewed-{env.name}:",
            "      - variables:",
            "          - name: CHANGE_SET_ARN",
            "      - step: *validate",
            "      - step:",
            "          <<: *execute-reviewed",
        ]
        if env.branch != env.name:
            lines += [
                "          script:",
                f'            - \'[ "$BITBUCKET_BRANCH" = {env.branch} ] || '
                f'{{ echo "Run this pipeline from {env.branch}." >&2; exit 1; }}\'',
                '            - bash scripts/deploy.sh execute "$BITBUCKET_DEPLOYMENT_ENVIRONMENT" '
                '"$CHANGE_SET_ARN" --authorize-execution "$CHANGE_SET_ARN"',
            ]
        lines += [f"          deployment: {_key(env.name)}"]
    return "\n".join(lines) + "\n"


def customize_pipeline(text: str, environments: tuple[Environment, ...]) -> str:
    """Regenerate the branch/custom sections; definitions keep their anchors and semantics."""
    head, marker, _ = text.partition("\npipelines:\n")
    if not marker or text.count(_MANUAL_GUARD) != 1:
        raise ValueError("bitbucket-pipelines.yml anchors not found")
    first = environments[0]
    head = head.replace(
        _MANUAL_GUARD,
        f'          - \'[ "$BITBUCKET_BRANCH" = {first.branch} ] || '
        f'{{ echo "Run deploy-{first.name}-manual from {first.branch}." >&2; exit 1; }}\'\n',
    )
    return head + "\n" + pipelines_block(environments)


def environments_conf(text: str, options: InitOptions, project_name: str) -> str:
    """Replace the commented sample row with active rows, keeping the header comments."""
    namespace = namespace_for(project_name)
    header = [
        line for line in text.splitlines() if line.startswith("# ") and "DEV_ACCOUNT" not in line
    ]
    rows = [
        f"{e.branch} {e.name} {e.variable_prefix}_ACCOUNT {options.aws_region} "
        f"{e.variable_prefix}_DEPLOYMENT_ROLE {e.variable_prefix}_EXECUTION_ROLE {namespace}"
        for e in options.environments
    ]
    return "\n".join([*header, *rows]) + "\n"


def apply_options(root: Path, options: InitOptions, project_name: str, prefix: str = "") -> None:
    """Post-process a rendered project; `prefix` is `infrastructure/` for the Hybrid layout."""
    if options.environments_configured:
        conf = root / f"{prefix}deployment/environments.conf"
        conf.write_text(
            environments_conf(conf.read_text(encoding="utf-8"), options, project_name),
            encoding="utf-8",
            newline="\n",
        )
    if options.workspace_configured:
        identities = root / f"{prefix}stacks/bootstrap/deployment-identities.yaml"
        identities.write_text(
            identities.read_text(encoding="utf-8").replace(
                WORKSPACE_PLACEHOLDER, options.bitbucket_workspace or WORKSPACE_PLACEHOLDER
            ),
            encoding="utf-8",
            newline="\n",
        )


def initialization_table(options: InitOptions) -> str:
    """Removable manifest metadata describing the chosen options (no secrets, no account IDs)."""
    names = ", ".join(f'"{e.name}"' for e in options.environments)
    region = f'region = "{options.aws_region}"\n' if options.aws_region else ""
    return (
        "\n[initialization]\n"
        f'ci = "{options.ci}"\n'
        f"environments = [{names}]\n"
        f"{region}"
        f"workspace-configured = {'true' if options.workspace_configured else 'false'}\n"
    )


def copier_data(options: InitOptions, project_name: str) -> dict[str, object]:
    """Copier variables describing the guided choices (defaults reproduce today's output)."""
    return {
        "ci": options.ci,
        "aws_region": options.aws_region or "",
        "environments": [
            {"name": e.name, "branch": e.branch, "upper": e.variable_prefix}
            for e in options.environments
        ],
        "namespace": namespace_for(project_name),
        "bitbucket_workspace_configured": options.workspace_configured,
    }
