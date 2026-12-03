from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from agentready.render.generator import generate_project

pytestmark = pytest.mark.security

FORBIDDEN = ("uv.lock", "ruff", "mypy", "standards/python.md", "uv run")
# Core-shared modules with unavoidable generic mentions: verification.py's family-neutral tool
# identity list (ruff/mypy are recognised executable names) and architecture_report.py's
# ruff lint pragma comment. Neither is CloudFormation guidance or a runnable instruction.
WHITELIST = {"scripts/verification.py", "scripts/architecture_report.py"}


@pytest.fixture(scope="module")
def cf_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("iso") / "infra-demo"
    generate_project(root, family="cloudformation")
    return root


def _text_files(root: Path) -> list[tuple[str, str]]:
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or ".git" in path.parts:
            continue
        try:
            found.append((path.relative_to(root).as_posix(), path.read_text(encoding="utf-8")))
        except UnicodeError:
            continue
    return found


def test_rt_gen_01_no_parameters_dir_or_mentions(cf_root: Path) -> None:
    assert not (cf_root / "parameters").exists()
    for rel, text in _text_files(cf_root):
        if rel.startswith(("docs/adr/", "docs/work/")):
            continue
        assert "parameters/" not in text, rel


def test_rt_gen_02_no_python_family_leakage(cf_root: Path) -> None:
    hits = [
        f"{rel}: {term}"
        for rel, text in _text_files(cf_root)
        if rel not in WHITELIST
        for term in FORBIDDEN
        if term in text
    ]
    assert hits == []


def _subcommands(root: Path) -> list[str]:
    tree = ast.parse((root / "scripts/project.py").read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "FORWARDED" for t in node.targets
        ):
            names.update(ast.literal_eval(node.value))
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument":
            for kw in node.keywords:
                if kw.arg == "choices":
                    names.update(
                        e.value
                        for e in getattr(kw.value, "elts", [])
                        if isinstance(e, ast.Constant)
                    )
    return sorted(names)


def test_rt_doc_04_every_subcommand_accepts_help(cf_root: Path) -> None:
    names = _subcommands(cf_root)
    assert {"check", "verify", "context", "route", "status"} <= set(names)
    for name in names:
        result = subprocess.run(
            [sys.executable, "scripts/project.py", name, "--help"],
            cwd=cf_root,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, (name, result.stderr[-300:])


def test_context_verify_command_is_family_aware(cf_root: Path) -> None:
    routes = (cf_root / "scripts/skill_routes.py").read_text(encoding="utf-8")
    assert 'VERIFY_COMMAND = "python scripts/project.py check"' in routes
    result = subprocess.run(
        [sys.executable, "scripts/context.py", "--format", "json"],
        cwd=cf_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
