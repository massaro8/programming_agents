from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from agentready.doctor.inspector import FindingStatus, inspect
from agentready.doctor.references import accepted_commands, find_reference_problems
from agentready.render.generator import generate_project

PROJECT_PY = """
COMMANDS = ("check", "verify", "context")
FORWARDED = ("work", "route")
parser.add_argument("command", choices=("sync", *FORWARDED))
x.add_parser("status")
"""


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _write(tmp_path, "scripts/project.py", PROJECT_PY)
    _write(tmp_path, "docs/agent/index.md", "# Index\n")
    _write(tmp_path, "docs/agent/standards/a.md", "# A\n")
    return tmp_path


def _kinds(root: Path) -> set[tuple[str, str]]:
    return {(p.kind, p.target) for p in find_reference_problems(root)}


def test_accepted_commands_are_read_statically(repo: Path) -> None:
    assert accepted_commands(repo) == {
        "check",
        "verify",
        "context",
        "work",
        "route",
        "sync",
        "status",
    }
    (repo / "scripts/project.py").write_text("def broken(:\n", encoding="utf-8")
    assert accepted_commands(repo) is None


def test_clean_guidance_passes(repo: Path) -> None:
    _write(
        repo,
        "AGENTS.md",
        "See [index](docs/agent/index.md#top), `docs/agent/standards/a.md:3`, `docs/agent/`,\n"
        "`stacks/<env>/x.yaml`, `docs/*.md`, [site](https://x.y/z), [m](mailto:a@b.c), [h](#h),\n"
        "`aud/sub`, `docs/work/checkpoints/`, `python scripts/project.py context --format json`.\n"
        "```\ndocs/missing/in-fence.md\n```\n",
    )
    assert find_reference_problems(repo) == []


def test_missing_path_link_and_import(repo: Path) -> None:
    _write(
        repo, "AGENTS.md", "Use `parameters/sandbox.json` and `docs/agent/standards/python.md`.\n"
    )
    _write(repo, "docs/agent/index.md", "[x](standards/python.md)\n")
    _write(repo, "CLAUDE.md", "@AGENTS.md\n@docs/gone.md\n")
    (repo / "parameters").mkdir()
    found = {(p.file, p.kind, p.target) for p in find_reference_problems(repo)}
    assert ("AGENTS.md", "missing-path", "parameters/sandbox.json") in found
    assert ("AGENTS.md", "missing-path", "docs/agent/standards/python.md") in found
    assert ("docs/agent/index.md", "missing-link", "standards/python.md") in found
    assert ("CLAUDE.md", "missing-link", "docs/gone.md") in found
    assert not any(f[2] == "AGENTS.md" for f in found)


def test_commands_and_options(repo: Path) -> None:
    _write(
        repo,
        "AGENTS.md",
        "`python scripts/project.py context --next`\n"
        "`python scripts/project.py frobnicate`\n"
        "`python scripts/project.py route <TYPE> --complexity LOCAL`\n"
        "`python scripts/project.py <cmd>`\n",
    )
    assert _kinds(repo) == {
        ("unknown-option", "context --next"),
        ("unknown-command", "frobnicate"),
    }


def test_command_checks_skipped_without_project_py(repo: Path) -> None:
    (repo / "scripts/project.py").unlink()
    _write(repo, "AGENTS.md", "`python scripts/project.py frobnicate`\n")
    assert find_reference_problems(repo) == []


def test_skill_files_are_in_scope_but_adrs_are_not(repo: Path) -> None:
    _write(repo, ".agents/skills/s/SKILL.md", "`docs/missing.md`\n")
    _write(repo, "docs/adr/0001.md", "`docs/missing.md` and `parameters/x`\n")
    found = find_reference_problems(repo)
    assert [(p.file, p.line) for p in found] == [(".agents/skills/s/SKILL.md", 1)]


_FAMILIES = (
    ("cloudformation", None, ()),
    ("python", "minimal", ()),
    ("python", "application", ()),
    ("python", "service", ()),
    ("python", None, ("cloudformation",)),
)


@pytest.mark.parametrize(("family", "profile", "components"), _FAMILIES)
def test_fresh_projects_have_no_reference_problems(
    tmp_path: Path, family: str, profile: str | None, components: tuple[str, ...]
) -> None:
    root = tmp_path / "demo-proj"
    generate_project(root, profile, family=family, components=components)
    assert find_reference_problems(root) == []
    report = inspect(root)
    finding = next(f for f in report.findings if f.check_id == "guidance.references")
    assert finding.status is FindingStatus.PASS
    result = subprocess.run(
        [sys.executable, "scripts/reference_check.py"], cwd=root, capture_output=True, text=True
    )
    assert (result.returncode, result.stdout) == (0, "")


def _cf(tmp_path: Path) -> Path:
    root = tmp_path / "infra-demo"
    generate_project(root, family="cloudformation")
    return root


def _references_finding(root: Path) -> FindingStatus:
    return next(f for f in inspect(root).findings if f.check_id == "guidance.references").status


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/reference_check.py"], cwd=root, capture_output=True, text=True
    )


def test_rt_doc_01_injected_broken_references_fail(tmp_path: Path) -> None:
    root = _cf(tmp_path)
    agents = root / "AGENTS.md"
    original = agents.read_text(encoding="utf-8")
    agents.write_text(
        original
        + "\nUse `parameters/sandbox.json`, [py](docs/agent/standards/python.md)"
        + " and `stacks/gone/`.\n",
        encoding="utf-8",
    )
    result = _run(root)
    assert result.returncode == 1
    assert "AGENTS.md:" in result.stdout
    for kind in (
        "missing-link: docs/agent/standards/python.md",
        "missing-path: parameters/sandbox.json",
    ):
        assert kind in result.stdout
    assert "missing-path: stacks/gone" in result.stdout
    assert _references_finding(root) is FindingStatus.FAIL
    agents.write_text(original + "\nSee `stacks/<domain>/x.yaml`.\n", encoding="utf-8")
    assert _run(root).returncode == 0
    assert _references_finding(root) is FindingStatus.PASS


def test_rt_doc_02_injected_bad_commands_fail(tmp_path: Path) -> None:
    root = _cf(tmp_path)
    agents = root / "AGENTS.md"
    original = agents.read_text(encoding="utf-8")
    agents.write_text(
        original + "\n`python scripts/project.py context --next`\n"
        "`python scripts/project.py frobnicate`\n",
        encoding="utf-8",
    )
    result = _run(root)
    assert result.returncode == 1
    assert "unknown-option: context --next" in result.stdout
    assert "unknown-command: frobnicate" in result.stdout
    assert _references_finding(root) is FindingStatus.FAIL


def test_readme_architecture_and_infrastructure_docs_are_in_scope(repo: Path) -> None:
    _write(repo, "README.md", "`docs/missing-readme.md`\n")
    _write(repo, "docs/ARCHITECTURE.md", "`docs/missing-arch.md`\n")
    _write(repo, "docs/START_HERE.md", "[guide](infrastructure/NOT_THERE.md)\n")
    _write(repo, "docs/infrastructure/ENGINEERING.md", "`parameters/x.json`\n")
    _write(repo, "docs/infrastructure/standards/iam.md", "`parameters/x.json`\n")
    _write(repo, "docs/infrastructure/adr/0001.md", "`parameters/x.json`\n")
    _write(repo, "docs/infrastructure/work/W001.md", "`parameters/x.json`\n")
    found = {(p.file, p.target) for p in find_reference_problems(repo)}
    assert found == {
        ("README.md", "docs/missing-readme.md"),
        ("docs/ARCHITECTURE.md", "docs/missing-arch.md"),
        ("docs/START_HERE.md", "infrastructure/NOT_THERE.md"),
        ("docs/infrastructure/ENGINEERING.md", "parameters/x.json"),
        ("docs/infrastructure/standards/iam.md", "parameters/x.json"),
    }


def test_hybrid_stale_parameters_reference_is_detected(tmp_path: Path) -> None:
    root = tmp_path / "demo-hybrid"
    generate_project(root, family="python", components=("cloudformation",))
    for rel in ("docs/infrastructure/ENGINEERING.md", "docs/infrastructure/standards/iam.md"):
        path = root / rel
        path.write_text(
            path.read_text(encoding="utf-8") + "\nStale: `parameters/x.json`.\n",
            encoding="utf-8",
            newline="\n",
        )
    found = {(p.file, p.target) for p in find_reference_problems(root)}
    assert ("docs/infrastructure/ENGINEERING.md", "parameters/x.json") in found
    assert ("docs/infrastructure/standards/iam.md", "parameters/x.json") in found
