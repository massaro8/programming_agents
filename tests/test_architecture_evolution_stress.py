"""Exercise evidence changes and detachment in a representative isolated application."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from agentready.architecture_report import render_report
from agentready.detach.service import detach_project
from agentready.render.generator import generate_project


@pytest.mark.skipif(sys.platform != "win32", reason="Windows short-path compatibility")
def test_skill_references_accept_windows_short_root(tmp_path: Path) -> None:
    import ctypes

    from agentready.skill_qa import check

    root = tmp_path / "application with long name"
    skill = root / ".agents/skills/sample/SKILL.md"
    skill.parent.mkdir(parents=True)
    policy = root / "docs/policy.md"
    policy.parent.mkdir()
    policy.write_text("Local project policy.", encoding="utf-8")
    sections = (
        "Purpose",
        "Positive triggers",
        "Exclusions",
        "Scope",
        "Procedure",
        "Verification",
        "Failure / escalation",
        "Output contract",
    )
    skill.write_text(
        "---\nname: sample\ndescription: Follow local project policy.\n---\n"
        + "\n".join(
            f"## {heading}\nFollow [policy](../../../docs/policy.md).\n" for heading in sections
        ),
        encoding="utf-8",
    )
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(root), buffer, len(buffer))
    if not size or buffer.value == str(root):
        pytest.skip("8.3 aliases are unavailable")
    assert check(Path(buffer.value)) == []
    (root / "README.md").write_text("# Application\nLocal application.", encoding="utf-8")
    output = render_report(root)
    assert render_report(Path(buffer.value), check=True) == output


@pytest.mark.parametrize("boundary", ("root", "docs"))
def test_report_rejects_junction_boundaries_without_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    root = tmp_path / "project"
    (root / "docs").mkdir(parents=True)
    (root / "README.md").write_text("# Project\nLocal application.", encoding="utf-8")
    (root / "docs/ARCHITECTURE.md").write_text("# Architecture\n", encoding="utf-8")
    target = root if boundary == "root" else root / "docs"
    monkeypatch.setattr(Path, "is_junction", lambda path: path == target)
    with pytest.raises(ValueError, match="junction"):
        render_report(root)
    assert not (root / "docs/generated").exists()


@pytest.mark.slow
def test_functional_evolution_and_detached_repeatability(tmp_path: Path) -> None:
    root = tmp_path / "document-service"
    generate_project(root, profile="service", components=("cloudformation",))
    package = root / "src/document_service/modules"
    for name, purpose, boundary in (
        ("documents", "Accept and process uploaded documents", "Object storage API"),
        ("analysis", "Extract structured document results", "External analysis service"),
        ("persistence", "Store processing results", "Database through a repository adapter"),
    ):
        directory = package / name
        directory.mkdir()
        (directory / "__init__.py").write_text("", encoding="utf-8")
        (root / f"docs/modules/{name}.md").write_text(
            f"# {name}\nResponsibility: {purpose}.\n"
            f"Public application surface: {name.title()}Service.\n"
            f"External boundaries: {boundary}.\nTests: Not documented.\n",
            encoding="utf-8",
        )
    service = package / "documents/__init__.py"
    service.write_text(
        "from document_service.modules import analysis, persistence\n", encoding="utf-8"
    )
    # Normal application execution may leave bytecode caches; they are not modules.
    (package / "__pycache__").mkdir()
    (root / "src/document_service.egg-info").mkdir()
    architecture = root / "docs/ARCHITECTURE.md"
    architecture.write_text(
        architecture.read_text(encoding="utf-8")
        + "\n## Functional flows\n\n"
        + "Upload -> documents -> analysis -> persistence -> result.\n",
        encoding="utf-8",
    )
    output = render_report(root)
    initial = output.read_bytes()
    text = initial.decode()
    for evidence in ("Accept and process", "External analysis service", "Upload", "DERIVED"):
        assert evidence in text
    assert render_report(root, check=True) == output
    card = root / "docs/modules/analysis.md"
    card.write_text(
        card.read_text(encoding="utf-8").replace("structured", "validated structured"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="stale"):
        render_report(root, check=True)
    render_report(root)
    assert output.read_bytes() != initial
    updated = output.read_bytes()
    detach_project(root)
    result = subprocess.run(
        [sys.executable, "scripts/project.py", "render"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert output.read_bytes() == updated
    assert not (root / ".agentready").exists()
    assert "from agentready" not in (root / "scripts/architecture_report.py").read_text(
        encoding="utf-8"
    )
    compile(service.read_text(), str(service), "exec")
