"""Deterministic work-type to skill and required-context routes."""

from __future__ import annotations

import argparse
import json

FAMILY = "python"
# Family-specific verification command (the generator rewrites it for non-Python families).
VERIFY_COMMAND = "uv run python scripts/project.py check"

EXPECTED_SKILLS = (
    "bug-investigation",
    "documentation",
    "feature-builder",
    "maintenance",
    "module-placement",
    "refactoring",
    "repo-explore",
    "security-review",
)

ROUTES = {
    "FEATURE": {
        "skill": "feature-builder",
        "workflow": "docs/agent/workflows/feature.md",
        "standards": ("docs/agent/standards/architecture.md", "docs/agent/standards/testing.md"),
    },
    "BUGFIX": {
        "skill": "bug-investigation",
        "workflow": "docs/agent/workflows/bugfix.md",
        "standards": ("docs/agent/standards/testing.md",),
    },
    "REFACTOR": {
        "skill": "refactoring",
        "workflow": "docs/agent/workflows/refactor.md",
        "standards": ("docs/agent/standards/architecture.md", "docs/agent/standards/testing.md"),
    },
    "MAINTENANCE": {
        "skill": "maintenance",
        "workflow": "docs/agent/workflows/maintenance.md",
        "standards": ("docs/agent/standards/dependencies.md",),
    },
    "DOCS": {
        "skill": "documentation",
        "workflow": "docs/agent/workflows/documentation.md",
        "standards": ("docs/agent/standards/documentation.md",),
    },
    "SECURITY": {
        "skill": "security-review",
        "workflow": "docs/agent/workflows/security.md",
        "standards": ("docs/agent/standards/security.md",),
    },
}

SECURITY_MODES = {
    "review-only": {"ready_item_required": False, "production_edits_allowed": False},
    "implementation": {"ready_item_required": True, "production_edits_allowed": True},
}

if FAMILY in ("cloudformation", "hybrid"):
    EXPECTED_SKILLS += ("aws-infrastructure-inspection",)
if FAMILY == "hybrid":
    EXPECTED_SKILLS += ("cloudformation-change",)
if FAMILY == "cloudformation":
    EXPECTED_SKILLS = tuple(
        "cloudformation-change" if name == "feature-builder" else name for name in EXPECTED_SKILLS
    )
    ROUTES["FEATURE"]["skill"] = "cloudformation-change"
    ROUTES["FEATURE"]["standards"] = (
        "docs/agent/standards/cloudformation.md",
        "docs/agent/standards/iam.md",
        "docs/agent/standards/testing.md",
    )
    ROUTES["SECURITY"]["standards"] = (
        "docs/agent/standards/security.md",
        "docs/agent/standards/iam.md",
    )

COMPLEXITIES = ("TRIVIAL", "LOCAL", "CROSS_MODULE", "ARCHITECTURAL")
RISK_SIGNALS = (
    "security",
    "auth",
    "permissions",
    "money",
    "payments",
    "migration",
    "concurrency",
    "secrets",
    "infrastructure",
    "destructive-data",
)
if FAMILY in ("cloudformation", "hybrid"):
    RISK_SIGNALS = (*RISK_SIGNALS, "iam", "network", "security-group")


def recommend(
    work_type: str,
    complexity: str = "LOCAL",
    risk: str = "NORMAL",
    risk_signals: tuple[str, ...] = (),
    unknown_area: bool = False,
    independent_domains: int = 0,
    work_status: str | None = None,
) -> dict[str, object]:
    """Recommend a bounded workflow from explicit signals; execute nothing."""
    if work_type not in ROUTES:
        raise ValueError(f"unsupported work type: {work_type}")
    if complexity not in COMPLEXITIES or risk not in ("NORMAL", "HIGH"):
        raise ValueError("invalid complexity or risk")
    if any(signal not in RISK_SIGNALS for signal in risk_signals):
        raise ValueError("unsupported risk signal")
    if independent_domains < 0:
        raise ValueError("independent domains must be nonnegative")
    if work_status not in (None, "BACKLOG", "READY", "IN_PROGRESS", "BLOCKED", "DONE"):
        raise ValueError("unsupported work status")
    high_risk = risk == "HIGH" or bool(risk_signals) or work_type == "SECURITY"
    level = COMPLEXITIES.index(complexity)
    plan = ("none", "micro-plan", "bounded-plan", "design-plan")[level]
    context = (
        "changed-file",
        "module-and-tests",
        "affected-boundaries-and-contracts",
        "architecture-and-affected-contracts",
    )[level]
    validation = (
        "targeted-check",
        "targeted-tests-and-checks",
        "affected-contracts-and-integration",
        "boundary-and-regression-gates",
    )[level]
    review = "self-review"
    model_class = ("FAST", "FAST", "BALANCED", "STRONG")[level]
    if high_risk:
        plan = "failure-and-rollback-plan"
        validation = "risk-regressions-and-relevant-broad-gates"
        review = "specialist-review"
        model_class = "STRONG"
        context = f"{context}-plus-risk-contracts"
    elif complexity == "ARCHITECTURAL":
        review = "architecture-review"
    subagent = "none"
    if unknown_area:
        subagent = "consider-read-only-explorer"
        if independent_domains >= 2:
            subagent = "consider-scoped-parallel-explorers"
    route = ROUTES[work_type]
    result = {
        "work_type": work_type,
        "complexity": complexity,
        "risk": "HIGH" if high_risk else "NORMAL",
        "risk_signals": sorted(set(risk_signals)),
        "skill": route["skill"],
        "workflow": route["workflow"],
        "standards": list(route["standards"]),
        "plan": plan,
        "context": context,
        "context_start": "CODEBASE_MAP-and-search" if unknown_area else "relevant-paths",
        "subagent": subagent,
        "validation": validation,
        "review": review,
        "model_class": model_class,
        "work_status": work_status,
        "feature_workflow_allowed": (
            work_status in ("READY", "IN_PROGRESS") if work_type == "FEATURE" else None
        ),
    }
    if FAMILY == "cloudformation":
        result.update(
            family=FAMILY,
            scope="explicit template, parameter and policy scope",
            impact_assessment="resource replacement, permissions and affected environments",
            security_review="required" if high_risk else "selected policy review",
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work_type", choices=tuple(ROUTES))
    parser.add_argument("--complexity", choices=COMPLEXITIES, default="LOCAL")
    parser.add_argument("--risk", choices=("NORMAL", "HIGH"), default="NORMAL")
    parser.add_argument("--risk-signal", choices=RISK_SIGNALS, action="append", default=[])
    parser.add_argument("--unknown-area", action="store_true")
    parser.add_argument("--independent-domains", type=int, default=0)
    parser.add_argument(
        "--work-status", choices=("BACKLOG", "READY", "IN_PROGRESS", "BLOCKED", "DONE")
    )
    parser.add_argument("--domain", choices=("python", "infrastructure", "aws-inspection", "both"))
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        result = recommend(
            args.work_type,
            args.complexity,
            args.risk,
            tuple(args.risk_signal),
            args.unknown_area,
            args.independent_domains,
            args.work_status,
        )
    except ValueError as exc:
        parser.error(str(exc))
    domain = args.domain or ("infrastructure" if FAMILY == "cloudformation" else "python")
    if FAMILY == "cloudformation" and domain in ("python", "both"):
        parser.error("Python domains require a Python repository")
    if domain != "python" and FAMILY == "python":
        parser.error("domain requires the CloudFormation family or component")
    if domain in ("infrastructure", "both", "aws-inspection"):
        result["domain"] = domain
        if domain == "aws-inspection":
            result["skills"] = ["aws-infrastructure-inspection"]
        elif args.work_type == "FEATURE":
            result["skills"] = (
                [result["skill"], "cloudformation-change"]
                if domain == "both"
                else ["cloudformation-change"]
            )
        else:
            result["skills"] = [result["skill"]]
        result["skill"] = result["skills"][0]
        if FAMILY == "hybrid":
            infrastructure_workflow = result["workflow"].replace(
                "docs/agent/", "docs/infrastructure/"
            )
            result["infrastructure_workflow"] = infrastructure_workflow
            if domain == "infrastructure":
                result["workflow"] = infrastructure_workflow
                result["standards"] = [
                    path.replace("docs/agent/", "docs/infrastructure/")
                    for path in result["standards"]
                ]
        if domain == "aws-inspection":
            result["workflow"] = "docs/infrastructure/ENGINEERING.md"
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for key, value in result.items():
            print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
