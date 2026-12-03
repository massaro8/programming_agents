"""The post-init report: what was created, what was checked, what is pending, what to do next.

It names only files that exist and never reports an external service (AWS, OIDC, a CI
provider) as configured or verified: generating its files proves nothing about it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agentready.render.options import InitOptions

CI_LABELS = {
    "bitbucket": "Bitbucket Pipelines",
    "github": "GitHub Actions (validation only)",
    "none": "none",
}


@dataclass(frozen=True, slots=True)
class Validation:
    """Local checks that ran during init (None: not run)."""

    doctor_healthy: bool | None = None
    doctor_problems: int = 0
    bootstrapped: bool = False


def _existing(root: Path, entries: list[tuple[str, str]]) -> list[str]:
    return [f"{label}: {path}" for label, path in entries if (root / path).exists()]


def report(
    root: Path,
    *,
    project_type: str,
    profile: str | None,
    options: InitOptions | None,
    validation: Validation,
) -> str:
    """Render the sections PROJECT CREATED ... DOCUMENTATION ENTRYPOINT."""
    infrastructure = project_type in ("cloudformation", "hybrid")
    prefix = "infrastructure/" if project_type == "hybrid" else ""
    label = {
        "python": "Python application",
        "cloudformation": "AWS CloudFormation infrastructure",
        "hybrid": "Hybrid (Python application + AWS CloudFormation)",
    }[project_type]
    lines = ["PROJECT CREATED", f"  {root}", f"  Type: {label}"]
    if profile and project_type != "cloudformation":
        lines.append(f"  Structure: {profile}")
    if infrastructure and options is not None:
        lines.append(f"  CI provider: {CI_LABELS[options.ci]}")

    components: list[tuple[str, str]] = []
    if project_type != "cloudformation":
        components += [("Python package", "src"), ("Tests", "tests")]
    if infrastructure:
        components += [
            ("Stack catalog", f"{prefix}stacks/catalog.conf"),
            ("Deployment environments", f"{prefix}deployment/environments.conf"),
            ("IAM bootstrap template", f"{prefix}stacks/bootstrap/deployment-identities.yaml"),
            ("Guard policies", f"{prefix}policies"),
            ("Deployment engine", "scripts/deploy.sh"),
        ]
    components += [
        ("Project commands", "scripts/project.py"),
        ("Agent instructions", "AGENTS.md"),
        ("Bitbucket pipeline", "bitbucket-pipelines.yml"),
        (
            "GitHub workflow (Python checks)" if project_type == "hybrid" else "GitHub workflow",
            ".github/workflows/ci.yml",
        ),
    ]
    lines.append("GENERATED COMPONENTS")
    lines += [f"  - {item}" for item in _existing(root, components)]

    lines.append("VALIDATION RESULTS")
    if validation.doctor_healthy is None:
        lines.append(f"  - Repository structure: not checked (agentready doctor {root})")
    elif validation.doctor_healthy:
        lines.append("  - Repository structure (agentready doctor): PASSED")
    else:
        lines.append(
            f"  - Repository structure (agentready doctor): FAILED, "
            f"{validation.doctor_problems} problem(s): agentready doctor {root}"
        )
    scope = {
        "python": "format, lint, types, tests",
        "cloudformation": "lint, policies, engine tests",
        "hybrid": "Python checks plus lint, policies, engine tests",
    }[project_type]
    state = "PASSED" if validation.bootstrapped else "NOT RUN yet"
    lines.append(f"  - Local validation ({scope}): {state}")

    pending: list[str] = []
    if not validation.bootstrapped:
        pending.append("Local preparation and validation: python scripts/project.py bootstrap")
    if infrastructure and options is not None:
        if options.ci == "bitbucket" and not options.workspace_configured:
            pending.append(
                "Bitbucket workspace: PENDING "
                f"({prefix}stacks/bootstrap/deployment-identities.yaml)"
            )
        if not options.environments_configured:
            pending.append(f"AWS environments: PENDING ({prefix}deployment/environments.conf)")
            if options.ci == "bitbucket":
                pending.append(
                    "  (the pipeline is pre-wired for dev and cert; if you already know your "
                    "environments, generating with --environments/--aws-region writes the file "
                    "and the pipeline together)"
                )
        if options.ci == "bitbucket":
            pending.append("AWS account (OIDC identity provider, IAM roles): NOT VERIFIED")
            pending.append("Bitbucket deployment environments and variables: NOT CONFIGURED")
            pending.append("OIDC authentication: NOT VERIFIED (test-<env>-oidc pipeline)")
            pending.append("Pipeline: GENERATED, NOT RUN")
            pending.append("Deployment readiness: NOT READY (complete the items above)")
        elif options.ci == "github":
            pending.append("Pipeline: GENERATED (validation only), NOT RUN")
            pending.append("Deployment readiness: NOT SUPPORTED with GitHub Actions")
        else:
            pending.append("Deployment readiness: NOT SUPPORTED without a CI provider")
        if project_type == "hybrid" and options.ci != "github":
            pending.append("GitHub workflow (Python checks): GENERATED, NOT RUN")
    elif (root / ".github/workflows/ci.yml").exists():
        pending.append("GitHub workflow: GENERATED, NOT RUN (runs on your first push)")
    lines.append("PENDING CONFIGURATION")
    lines += [f"  - {item}" for item in pending] or ["  - none"]

    lines.append("NEXT RECOMMENDED ACTION")
    if not validation.bootstrapped:
        lines.append(f"  cd {root}")
        lines.append("  python scripts/project.py bootstrap   (first run installs pinned tools:")
        lines.append("  several minutes, mostly without output)")
    elif infrastructure:
        lines.append(f"  cd {root}")
        lines.append("  python scripts/setup_status.py   (shows the next pending setup step)")
    else:
        lines.append(f"  cd {root}")
        lines.append("  python scripts/project.py context   (points to the next work item)")
    if (
        infrastructure
        and (root / "scripts/setup_status.py").exists()
        and not validation.bootstrapped
    ):
        lines.append("  Then track the remaining setup with: python scripts/setup_status.py")

    lines.append("DOCUMENTATION ENTRYPOINT")
    if infrastructure and (root / "docs/START_HERE.md").exists():
        lines.append("  docs/START_HERE.md (every step with its expected result)")
    else:
        lines.append("  README.md (Getting started); AGENTS.md for coding agents")
    return "\n".join(lines) + "\n"
