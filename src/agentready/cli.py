"""CLI entry point for project generation and deterministic diagnostics."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from io import TextIOWrapper
from pathlib import Path

from agentready import __version__
from agentready.architecture_report import render_report
from agentready.detach.service import DetachError, detach_project
from agentready.doctor.inspector import format_report, inspect
from agentready.doctor.serialization import serialize_report
from agentready.render.generator import GeneratorError, generate_project
from agentready.render.options import InitOptions


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentready",
        description="Detachable repository engineering layer for coding agents.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"agentready {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")
    init_parser = subparsers.add_parser(
        "init", help="create a trusted Python or CloudFormation project"
    )
    init_parser.add_argument("target", type=Path)
    init_parser.add_argument(
        "--into-existing",
        action="store_true",
        help="preserve an existing Git repository containing only supported bootstrap files",
    )
    init_parser.add_argument(
        "--family",
        choices=("python", "cloudformation"),
        default=None,
        help="project family (default: python; --guided asks)",
    )
    init_parser.add_argument(
        "--with", dest="components", action="append", choices=("cloudformation",), default=[]
    )
    init_parser.add_argument(
        "--profile",
        choices=("minimal", "application", "service", "infrastructure"),
        default=None,
        help="structure profile (Python: minimal; CloudFormation: infrastructure)",
    )
    init_parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="prepare and validate the generated project with uv",
    )
    init_parser.add_argument("--ci", choices=("bitbucket", "github", "none"), default=None)
    init_parser.add_argument("--bitbucket-workspace", metavar="SLUG", default=None)
    init_parser.add_argument("--aws-region", metavar="REGION", default=None)
    init_parser.add_argument(
        "--environments",
        metavar="LIST",
        default=None,
        help="comma separated name[=branch], one branch per environment (e.g. dev,prod=main)",
    )
    init_parser.add_argument(
        "--guided",
        action="store_true",
        help="ask step by step (project type, quick start or advanced) and confirm a summary",
    )
    doctor_parser = subparsers.add_parser("doctor", help="inspect a repository")
    bootstrap_parser = subparsers.add_parser(
        "bootstrap", help="prepare or retry an existing project"
    )
    bootstrap_parser.add_argument("path", nargs="?", type=Path, default=Path("."))
    doctor_parser.add_argument("path", nargs="?", type=Path, default=Path("."))
    doctor_parser.add_argument("--format", choices=("human", "json"), default="human")
    report_parser = subparsers.add_parser(
        "render", help="render a deterministic architecture report"
    )
    report_parser.add_argument("path", nargs="?", type=Path, default=Path("."))
    report_parser.add_argument("--format", choices=("html", "pdf"), default="html")
    report_parser.add_argument("--output", type=Path)
    report_parser.add_argument("--check", action="store_true", help="fail if the report is stale")
    detach_parser = subparsers.add_parser("detach", help="remove AgentReady maintenance metadata")
    detach_parser.add_argument("path", nargs="?", type=Path, default=Path("."))
    for command in ("skill", "hooks", "checkpoint", "resume"):
        capability = subparsers.add_parser(command, help=f"repository-local {command} tools")
        capability.add_argument("--path", type=Path, default=Path("."))
        capability.add_argument("arguments", nargs=argparse.REMAINDER)
    return parser


_INFRA_FLAGS = "--ci, --bitbucket-workspace, --aws-region and --environments"


def _init_options(args: argparse.Namespace) -> InitOptions | None:
    """Resolve init options from flags; None for a Python project without infrastructure."""
    from agentready.render.options import OptionsError, build_options

    given = (args.ci, args.bitbucket_workspace, args.aws_region, args.environments)
    infrastructure = args.family == "cloudformation" or bool(args.components)
    if not infrastructure:
        if any(value is not None for value in given):
            raise OptionsError(
                f"{_INFRA_FLAGS} require --family cloudformation or --with cloudformation"
            )
        return None
    return build_options(
        ci=args.ci,
        workspace=args.bitbucket_workspace,
        region=args.aws_region,
        environments=args.environments,
        project_name=args.target.name,
    )


def _guided(args: argparse.Namespace) -> InitOptions | None:
    """Run the wizard and apply its answers to ``args``; raises Cancelled or OptionsError."""
    from agentready.render.generator import preflight
    from agentready.render.options import OptionsError, build_options
    from agentready.render.wizard import Given, run_wizard

    preflight(args.target, into_existing=args.into_existing)
    flags = (args.ci, args.bitbucket_workspace, args.aws_region, args.environments)
    if (args.aws_region is None) != (args.environments is None):
        raise OptionsError("--aws-region and --environments must be given together")
    # Narrow the project types to what the given flags allow, before any question.
    allowed = ["python", "cloudformation", "hybrid"]
    if any(value is not None for value in flags):
        allowed.remove("python")
    if args.profile == "infrastructure":
        allowed = [value for value in allowed if value == "cloudformation"]
    elif args.profile is not None:
        allowed = [value for value in allowed if value != "cloudformation"]
    project_type = "hybrid" if args.components else args.family
    if not allowed or (project_type is not None and project_type not in allowed):
        raise OptionsError(
            "the given --family/--with, --profile and "
            f"{_INFRA_FLAGS} options do not describe one project type"
        )
    plan = run_wizard(
        args.target,
        Given(
            project_type=project_type,
            allowed_types=tuple(allowed),
            profile=args.profile if args.profile != "infrastructure" else None,
            ci=args.ci,
            workspace=args.bitbucket_workspace,
            region=args.aws_region,
            environments=args.environments,
            bootstrap=args.bootstrap,
        ),
        ask=input,
        say=print,
    )
    args.family, args.components = plan.family, list(plan.components)
    args.profile = plan.structure_profile or args.profile
    args.bootstrap = plan.bootstrap
    if not plan.infrastructure:
        return None
    return build_options(
        ci=plan.ci,
        workspace=plan.workspace,
        region=plan.region,
        environments=plan.environments,
        project_name=args.target.name,
    )


def _project_type(args: argparse.Namespace) -> str:
    if args.components:
        return "hybrid"
    return "cloudformation" if args.family == "cloudformation" else "python"


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in ("skill", "hooks", "checkpoint", "resume"):
        if args.command == "skill":
            from agentready.skill_qa import main as capability_main
        elif args.command == "hooks":
            from agentready.hooks import main as capability_main
        else:
            from agentready.continuity import main as capability_main
        parameters = args.arguments
        if args.command in ("checkpoint", "resume"):
            parameters = [args.command, *parameters]
        return capability_main(parameters, args.path.absolute())
    if args.command == "init":
        from agentready.render.options import OptionsError
        from agentready.render.wizard import Cancelled

        try:
            options = _guided(args) if args.guided else _init_options(args)
        except Cancelled:
            print("Cancelled: nothing was written.", file=sys.stderr)
            return 1
        except (OptionsError, GeneratorError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        args.family = args.family or "python"
        try:
            generate_project(
                args.target,
                profile=args.profile,
                family=args.family,
                components=args.components,
                into_existing=args.into_existing,
                options=options,
            )
        except (GeneratorError, TypeError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        from agentready.render.next_steps import Validation
        from agentready.render.next_steps import report as next_steps_report

        validation = Validation()
        if args.bootstrap:
            from agentready.bootstrap import BootstrapError, bootstrap_project

            if args.guided:
                print("Preparing the project (uv, pinned tools, local validation)...")
            try:
                bootstrap_project(args.target)
            except BootstrapError as exc:
                print(f"error: {exc}", file=sys.stderr)
                print(
                    f"The project was created at {args.target}; fix the cause, then run "
                    "`python scripts/project.py bootstrap` there.",
                    file=sys.stderr,
                )
                return 1
            validation = Validation(doctor_healthy=True, bootstrapped=True)
        elif args.guided:
            checked = inspect(args.target)
            failed = [f for f in checked.findings if f.status.value == "FAIL"]
            validation = Validation(doctor_healthy=checked.healthy, doctor_problems=len(failed))
        print(f"Created project at {args.target}")
        print()
        print(
            next_steps_report(
                args.target,
                project_type=_project_type(args),
                profile=args.profile or ("minimal" if args.family == "python" else None),
                options=options,
                validation=validation,
            ),
            end="",
        )
        return 0
    if args.command == "bootstrap":
        from agentready.bootstrap import BootstrapError, bootstrap_project

        try:
            bootstrap_project(args.path)
        except (BootstrapError, ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Prepared project at {args.path}")
        return 0
    if args.command == "doctor":
        report = inspect(args.path)
        if args.format == "json":
            print(serialize_report(report, args.path), end="")
        else:
            print(format_report(report))
        return 0 if report.healthy else 1
    if args.command == "render":
        try:
            output = render_report(
                args.path, output=args.output, check=args.check, format=args.format
            )
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Architecture report at {output}")
        return 0
    if args.command == "detach":
        try:
            detach_project(args.path)
        except (DetachError, TypeError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Detached AgentReady metadata from {args.path}")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
