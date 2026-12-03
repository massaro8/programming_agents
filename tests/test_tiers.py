"""The tier runner's changed-file mapping is explicit, so it is itself tested."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def tiers() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "test_tiers_runner", ROOT / "scripts/test_tiers.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_mapped_module_exists(tiers: ModuleType) -> None:
    existing = set(tiers.all_modules())
    mapped = {name for _pattern, names in tiers.RULES for name in names}
    assert mapped <= existing, sorted(mapped - existing)


def test_rules_compile_and_engine_paths_are_recognised(tiers: ModuleType) -> None:
    for pattern, _names in tiers.RULES:
        re.compile(pattern)
    prefix = "src/agentready/templates/cloudformation/template/"
    modules, engine, _ = tiers.select([prefix + "scripts/deploy.sh"])
    assert engine and "test_cfn_standard" in modules
    _, engine, _ = tiers.select([prefix + "scripts/fixture_check.py"])
    assert not engine


def test_mapping_samples(tiers: ModuleType) -> None:
    modules, engine, _ = tiers.select(["src/agentready/identifier_scan.py"])
    assert modules == ["test_identifier_scan"] and not engine
    modules, _, _ = tiers.select(["tests/test_bootstrap.py"])
    assert modules == ["test_bootstrap"]
    modules, _, _ = tiers.select(["src/agentready/core/families.py"])
    assert modules == tiers.all_modules()
    assert tiers.select(["docs/audits/x.md"]) == ([], False, [])


def test_fast_never_includes_heavy_or_rendering_tests(tiers: ModuleType) -> None:
    for name in ("not slow", "not engine", "not generated_project"):
        assert name in tiers.FAST_EXPRESSION
