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
    init_parser.add_argument("--family", choices=("python", "cloudformation"), default="python")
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
        try:
            generate_project(
                args.target,
                profile=args.profile,
                family=args.family,
                components=args.components,
                into_existing=args.into_existing,
            )
        except (GeneratorError, TypeError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if args.bootstrap:
            from agentready.bootstrap import BootstrapError, bootstrap_project

            try:
                bootstrap_project(args.target)
            except BootstrapError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
        print(f"Created project at {args.target}")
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
