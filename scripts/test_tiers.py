#!/usr/bin/env python3
"""Run the AgentReady verification tiers: fast, focused or full.

    uv run python scripts/test_tiers.py fast
    uv run python scripts/test_tiers.py focused [--base main] [--with-slow] [--with-engine]
    uv run python scripts/test_tiers.py full [-- extra pytest args]
    uv run python scripts/test_tiers.py shard <name>   # CI: one slice of FULL
    uv run python scripts/test_tiers.py check-shards   # CI: shards partition the whole suite

FAST and FOCUSED are inner-loop aids. They are NOT equivalent to FULL and never replace it before
merging; CI runs FULL. Tier membership comes from pytest markers (see tests/conftest.py).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# FAST: tests that do not render a project (pure unit tests, including the cheap security
# regressions: pipeline lint, identifier scan, environment contracts, AWS inspection, ...).
# Never contains ``slow`` or ``engine`` (minutes each on Windows).
FAST_EXPRESSION = "not slow and not engine and not generated_project"
# FOCUSED = FAST + the modules mapped from the changed files (security regressions that must render
# a project are included through that mapping; they are always part of FULL).

# CI shards: a mutually exclusive, exhaustive partition of the complete suite (verified by
# ``check-shards``). Engine tests are also ``slow``, hence ``slow`` excludes them explicitly.
GENERATED_SPLIT = 3  # CI splits the project-rendering shard by hash of module name (conftest.py)
SHARDS: dict[str, tuple[str, tuple[str, ...], dict[str, str]]] = {
    "unit": ("not slow and not generated_project", (), {}),
    **{
        f"generated-{index}": (
            "not slow and generated_project",
            (),
            {"AGENTREADY_TEST_SHARD": f"{index}/{GENERATED_SPLIT}"},
        )
        for index in range(GENERATED_SPLIT)
    },
    "slow": ("slow and not engine", (), {}),
    "engine-standalone": ("engine", ("-k", "standalone"), {}),
    "engine-hybrid": ("engine", ("-k", "hybrid"), {}),
}

NOT_EQUIVALENT = (
    "NOTE: this tier is NOT equivalent to the FULL suite (`uv run pytest`). It is an inner-loop "
    "check only; CI and pre-merge verification must run FULL."
)

STATIC_COMMANDS = (
    ("ruff format --check", [sys.executable, "-m", "ruff", "format", "--check", "."]),
    ("ruff check", [sys.executable, "-m", "ruff", "check", "."]),
    ("mypy src", [sys.executable, "-m", "mypy", "src"]),
)

# Explicit, tested mapping from changed paths to the test modules that exercise them.
CFN = (
    "test_cfn_standard",
    "test_cfn_engine_pipeline",
    "test_cloudformation",
    "test_composition",
    "test_family_isolation",
    "test_guided_init",
    "test_identifier_scan",
    "test_infrastructure_tools",
    "test_bootstrap",
    "test_aws_inspection",
    "test_official_documentation",
    "test_references",
    "test_architecture_evolution_stress",
    "test_adversarial_boundaries",
)
PYTHON_TEMPLATE = (
    "test_generated_architecture",
    "test_generated_context",
    "test_generated_project",
    "test_stress_diagnostics",
    "test_stress_guidance",
    "test_stress_inventory",
    "test_stress_maintenance",
    "test_task_routing",
    "test_work_registry",
    "test_skill_contract",
    "test_project",
    "test_verification",
    "test_evolution",
)
INIT = (
    "test_wizard",
    "test_init",
    "test_existing_init",
    "test_guided_init",
    "test_family_lifecycle",
    "test_final_ux",
    "test_smoke",
    "test_adversarial_boundaries",
)
DOCTOR = (
    "test_doctor",
    "test_doctor_json",
    "test_references",
    "test_codebase_map",
    "test_evolution",
    "test_family_lifecycle",
)
DETACH = ("test_detach", "test_detached_project", "test_continuity_untracked", "test_ownership")

# (regular expression on the POSIX repository-relative path, modules to run). First match wins.
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        r"^src/agentready/templates/cloudformation/template/(docs/|scripts/setup_status\.py$)",
        (*CFN, "test_docs_contract", "test_setup_status", "test_references"),
    ),
    (r"^src/agentready/templates/cloudformation/", CFN),
    (r"^src/agentready/templates/python/", PYTHON_TEMPLATE),
    (r"^src/agentready/render/", INIT + CFN[:4] + ("test_generated_context",)),
    (r"^src/agentready/cli\.py$", (*INIT, "test_doctor_json")),
    (r"^src/agentready/doctor/", (*DOCTOR, "test_doctor_providers")),
    (r"^src/agentready/detach/", DETACH),
    (
        r"^src/agentready/architecture_report\.py$",
        ("test_architecture_report", "test_report_integration"),
    ),
    (r"^src/agentready/aws_inspection\.py$", ("test_aws_inspection",)),
    (r"^src/agentready/bootstrap\.py$", ("test_bootstrap",)),
    (r"^src/agentready/continuity\.py$", ("test_continuity_untracked", "test_evolution")),
    (r"^src/agentready/environment_contracts\.py$", ("test_environment_contracts",)),
    (r"^src/agentready/hooks\.py$", ("test_evolution", "test_continuity_untracked")),
    (r"^src/agentready/identifier_scan\.py$", ("test_identifier_scan",)),
    (r"^src/agentready/infrastructure_tools\.py$", ("test_infrastructure_tools",)),
    (r"^src/agentready/skill_qa\.py$", ("test_skill_contract", "test_task_routing")),
    (r"^src/agentready/verification\.py$", ("test_verification",)),
    (r"^src/agentready/(local_paths|core/ownership)\.py$", INIT + DETACH),
    (r"^scripts/generate_codebase_map\.py$", ("test_codebase_map",)),
    (r"^tests/(test_\w+)\.py$", ()),  # handled specially: the changed module itself
)
# Changes with a wide blast radius: run every non-heavy module.
BROAD = (
    r"^src/agentready/core/",
    r"^src/agentready/__init__\.py$",
    r"^pyproject\.toml$",
    r"^uv\.lock$",
    r"^tests/conftest\.py$",
    r"^scripts/test_tiers\.py$",
)
# Paths whose behaviour is only qualified by the generated offline engine suite (7+ minutes each).
ENGINE_PATHS = (
    r"^src/agentready/templates/cloudformation/template/tests/engine/",
    r"^src/agentready/templates/cloudformation/template/scripts/(deploy|cfn_lib)\.sh$",
)


def all_modules() -> list[str]:
    return sorted(path.stem for path in (ROOT / "tests").glob("test_*.py"))


def select(changed: list[str]) -> tuple[list[str], bool, list[str]]:
    """Map changed paths to (test modules, engine suite relevant, human-readable reasons)."""
    modules: set[str] = set()
    reasons: list[str] = []
    engine = False
    for path in changed:
        engine = engine or any(re.search(pattern, path) for pattern in ENGINE_PATHS)
        if any(re.search(pattern, path) for pattern in BROAD):
            modules.update(all_modules())
            reasons.append(f"{path}: broad change, all modules")
            continue
        for pattern, targets in RULES:
            found = re.search(pattern, path)
            if not found:
                continue
            if found.groups():
                modules.add(found.group(1))
                reasons.append(f"{path}: itself")
            else:
                modules.update(targets)
                reasons.append(f"{path}: {len(targets)} module(s)")
            break
    existing = set(all_modules())
    return sorted(modules & existing), engine, reasons


def changed_files(base: str) -> list[str]:
    def git(*args: str) -> list[str]:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
        return [line for line in done.stdout.splitlines() if line]

    anchor = git("merge-base", "HEAD", base)[0]
    return sorted(
        {*git("diff", "--name-only", anchor), *git("ls-files", "--others", "--exclude-standard")}
    )


def run(label: str, command: list[str], env: dict[str, str] | None = None) -> tuple[int, float]:
    print(f"\n==> {label}: {' '.join(command)}", flush=True)
    started = time.monotonic()
    code = subprocess.run(command, cwd=ROOT, env={**os.environ, **(env or {})}).returncode
    return code, time.monotonic() - started


def pytest_command(*arguments: str) -> list[str]:
    return [sys.executable, "-m", "pytest", "-q", "--durations=10", *arguments]


def collected(*arguments: str, env: dict[str, str] | None = None) -> set[str]:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )
    if done.returncode not in (0, 5):
        print(done.stdout + done.stderr)
        raise SystemExit(done.returncode)
    return {line for line in done.stdout.splitlines() if "::" in line}


def check_shards() -> int:
    everything = collected()
    seen: dict[str, str] = {}
    problems: list[str] = []
    for name, (expression, extra, env) in SHARDS.items():
        members = collected("-m", expression, *extra, env=env)
        print(f"shard {name}: {len(members)} tests")
        for node in members:
            if node in seen:
                problems.append(f"{node} is in shards {seen[node]} and {name}")
            seen[node] = name
    problems += [f"{node} is in no shard" for node in sorted(everything - set(seen))]
    print(f"total collected: {len(everything)}; sharded: {len(seen)}")
    for problem in problems:
        print(f"ERROR: {problem}")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("tier", choices=("fast", "focused", "full", "shard", "check-shards"))
    parser.add_argument("--base", default="main", help="focused: base ref (default: main)")
    parser.add_argument("--with-slow", action="store_true", help="focused: include @slow tests")
    parser.add_argument("--with-engine", action="store_true", help="focused: include engine suite")
    parser.add_argument("--dry-run", action="store_true", help="print the plan, run nothing")
    parser.add_argument("pytest_args", nargs="*", help="extra pytest arguments after `--`")
    args = parser.parse_args(argv)

    plan: list[tuple[str, list[str]]] = []
    shard_env: dict[str, str] = {}
    shard_name = ""
    if args.tier == "check-shards":
        return check_shards()
    if args.tier == "shard":
        if len(args.pytest_args) < 1 or args.pytest_args[0] not in SHARDS:
            parser.error(f"shard requires one of: {', '.join(SHARDS)}")
        expression, extra, shard_env = SHARDS[args.pytest_args[0]]
        plan = [
            (
                "pytest shard " + args.pytest_args[0],
                pytest_command("-m", expression, *extra, *args.pytest_args[1:]),
            )
        ]
        shard_name = args.pytest_args[0]
    elif args.tier == "fast":
        plan = [
            *STATIC_COMMANDS,
            ("pytest FAST", pytest_command("-m", FAST_EXPRESSION, *args.pytest_args)),
        ]
    elif args.tier == "full":
        plan = [
            *STATIC_COMMANDS,
            ("pytest FULL", pytest_command(*args.pytest_args)),
            ("codebase map", [sys.executable, "scripts/generate_codebase_map.py", "--check"]),
        ]
    else:
        modules, engine, reasons = select(changed_files(args.base))
        print(f"Changed-file mapping against {args.base}:")
        for reason in reasons or ["(no mapped changes; FAST selection only)"]:
            print(f"  {reason}")
        heavy = [] if args.with_slow else ["slow"]
        if not args.with_engine:
            heavy.append("engine")
        expression = " and ".join(f"not {name}" for name in heavy) or "True"
        targets = [f"tests/{name}.py" for name in modules]
        plan = list(STATIC_COMMANDS)
        if targets:
            plan.append(
                (
                    "pytest mapped modules",
                    pytest_command("-m", expression, *targets, *args.pytest_args),
                )
            )
        rest = [f"--ignore={target}" for target in targets]
        plan.append(
            (
                "pytest FAST selection",
                pytest_command("-m", FAST_EXPRESSION, *rest, *args.pytest_args),
            )
        )
        if engine and not args.with_engine:
            print(
                "WARNING: engine files changed but the 7+ minute engine suite is NOT run "
                "(use --with-engine or FULL)."
            )
    if args.tier == "shard":
        print(f"SHARD {shard_name}: one slice of FULL; FULL is the union of every shard (CI).")
    else:
        print(NOT_EQUIVALENT if args.tier != "full" else "FULL: complete suite, equivalent to CI.")
    if args.dry_run:
        for label, command in plan:
            print(f"[dry-run] {label}: {' '.join(command)}")
        return 0
    failures = 0
    timings = []
    for label, command in plan:
        code, seconds = run(label, command, shard_env)
        timings.append((label, code, seconds))
        failures += code != 0
    print("\nSummary:")
    for label, code, seconds in timings:
        print(f"  {'PASS' if code == 0 else 'FAIL'}  {seconds:7.1f}s  {label}")
    print(f"  total {sum(item[2] for item in timings):.1f}s")
    if args.tier not in ("full", "shard"):
        print(NOT_EQUIVALENT)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
