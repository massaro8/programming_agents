"""The test-suite render cache must be indistinguishable from a fresh render and never shared."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentready.render import generator
from agentready.render.generator import GeneratorError, generate_project

CONFIGS = (
    pytest.param({"profile": "minimal"}, id="python"),
    pytest.param({"family": "cloudformation"}, id="cloudformation"),
    # The hybrid render alone takes ~90 s on Windows (copier spawns git once per file).
    pytest.param({"components": ("cloudformation",)}, id="hybrid", marks=pytest.mark.slow),
)


def _tree(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.mark.parametrize("config", CONFIGS)
def test_cached_copy_equals_fresh_render_and_is_isolated(tmp_path: Path, config: dict) -> None:
    fresh = tmp_path / "fresh" / "probe-app"
    generator.generate_project(fresh, **config)  # the real, uncached generator

    first = tmp_path / "first" / "probe-app"
    generate_project(first, **config)
    assert _tree(first) == _tree(fresh)

    # Mutating one copy must not leak into the next request for the same render.
    (first / "README.md").write_text("mutated", encoding="utf-8")
    (first / "stray.txt").write_text("stray", encoding="utf-8")
    second = tmp_path / "second" / "probe-app"
    generate_project(second, **config)
    assert _tree(second) == _tree(fresh)
    assert first.resolve() != second.resolve()


def test_cache_does_not_hide_generation_errors(tmp_path: Path) -> None:
    with pytest.raises(GeneratorError):
        generate_project(tmp_path / "Bad_Name")
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "file.txt").write_text("x", encoding="utf-8")
    with pytest.raises(GeneratorError, match="must be empty"):
        generate_project(occupied)
