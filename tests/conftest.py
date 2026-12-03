"""Shared test infrastructure: tier classification and an immutable generated-project cache.

Tiers (see docs/audits/AR-CF-FINAL-003/01_TEST_OPTIMIZATION.md and scripts/test_tiers.py):

* ``generated_project`` is applied automatically to every test whose body, same-module helpers or
  fixtures call ``generate_project`` (or run ``agentready init``). Nobody maintains a list.
* ``engine`` and ``slow`` are explicit markers on the few tests that run the generated bash engine
  suite or other multi-minute work.
* ``security`` is an explicit module-level ``pytestmark`` on regression suites for security
  boundaries. It is a label for selection (``-m security``); FAST does not use it, so security
  tests that render a project run in FOCUSED (when their area changed) and always in FULL.

Render cache: copier rendering dominates the suite. ``generate_project`` is wrapped so that an
identical request (same target leaf name, profile, family, components, options) is rendered once per
session into a private cache directory and every test receives its own ``shutil.copytree`` copy.
The cache is never handed to a test, so a test cannot mutate what another test receives.
``AGENTREADY_TEST_NO_RENDER_CACHE=1`` disables it and always renders fresh.
"""

from __future__ import annotations

import os
import shutil
import types
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest import mock

import copier._main as copier_main
import pytest

from agentready import cli
from agentready.core.project import Project
from agentready.render import generator

_REAL_GENERATE = generator.generate_project
_CACHE_DISABLED = os.environ.get("AGENTREADY_TEST_NO_RENDER_CACHE") == "1"

# Markers: see [tool.pytest.ini_options] in pyproject.toml (run with --strict-markers).


# --- automatic classification ----------------------------------------------------------------


def _code_objects(code: types.CodeType) -> Iterator[types.CodeType]:
    yield code
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            yield from _code_objects(const)


def _select_hash_shard(config: pytest.Config, items: list[pytest.Item]) -> None:
    """``AGENTREADY_TEST_SHARD=i/n`` keeps the test modules whose path hashes to ``i`` (CI only).

    Whole modules stay together so module-scoped fixtures and the render cache keep their locality;
    the partition is automatic, so there is no list of modules to maintain.
    """
    value = os.environ.get("AGENTREADY_TEST_SHARD")
    if not value:
        return
    index, count = (int(part) for part in value.split("/"))
    kept: list[pytest.Item] = []
    dropped: list[pytest.Item] = []
    for item in items:
        bucket = zlib.crc32(item.path.name.encode()) % count
        (kept if bucket == index else dropped).append(item)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept


def _strings(constants: tuple[Any, ...]) -> Iterator[str]:
    for const in constants:
        if isinstance(const, str):
            yield const
        elif isinstance(const, tuple | frozenset):
            yield from _strings(tuple(const))


def _renders(
    func: Callable[..., Any],
    module_globals: dict[str, Any],
    resolve: Callable[[str], list[Callable[..., Any]]],
    seen: set[int],
) -> bool:
    """Whether ``func`` (transitively through same-module helpers/fixtures) renders a project."""
    func = getattr(func, "__wrapped__", func)
    code = getattr(func, "__code__", None)
    if code is None or id(code) in seen:
        return False
    seen.add(id(code))
    for unit in _code_objects(code):
        names = set(unit.co_names)
        if "generate_project" in names:
            return True
        strings = set(_strings(unit.co_consts))
        if "main" in names and "init" in strings:  # agentready.cli.main(["init", ...])
            return True
        # subprocess: ``agentready init <target>`` / ``python -m agentready.cli init <target>``
        if "init" in strings and any(text.split(".")[0] == "agentready" for text in strings):
            return True
        for name in names:
            helper = module_globals.get(name)
            if isinstance(helper, types.FunctionType) and _renders(
                helper, module_globals, resolve, seen
            ):
                return True
        if "getfixturevalue" in names:
            for name in strings:
                if any(
                    _renders(fixture, module_globals, resolve, seen) for fixture in resolve(name)
                ):
                    return True
    return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    _select_hash_shard(config, items)
    for item in items:
        function = getattr(item, "function", None)
        if function is None:
            continue
        module_globals = getattr(item.module, "__dict__", {})
        manager = item.session._fixturemanager  # type: ignore[attr-defined]

        def resolve(name: str, item: pytest.Item = item, manager: Any = manager) -> list[Any]:
            return [definition.func for definition in manager.getfixturedefs(name, item) or ()]

        seen: set[int] = set()
        candidates = [function]
        for definitions in item._fixtureinfo.name2fixturedefs.values():  # type: ignore[attr-defined]
            candidates.extend(definition.func for definition in definitions)
        if any(_renders(candidate, module_globals, resolve, seen) for candidate in candidates):
            item.add_marker(pytest.mark.generated_project)


# --- immutable render cache -------------------------------------------------------------------

_ENTRIES: dict[tuple[Any, ...], Path] = {}
_STATS = [0, 0]  # real renders, served requests
_CACHE_ROOT: list[Path] = []


def _cached_generate(
    target: Path,
    profile: str | None = None,
    *,
    family: str = "python",
    components: tuple[str, ...] | list[str] = (),
    into_existing: bool = False,
    options: Any = None,
) -> Project:
    """Serve identical pristine renders by copying a once-rendered tree, never by sharing it."""
    pristine = isinstance(target, Path) and not into_existing
    absolute = target if target.is_absolute() else Path.cwd() / target
    # Anything unusual (existing content, links, relative oddities) goes through the real code.
    if (
        not pristine
        or (absolute.exists() and (not absolute.is_dir() or any(absolute.iterdir())))
        or any(p.is_symlink() or p.is_junction() for p in (absolute, *absolute.parents))
        or ".." in absolute.parts
    ):
        return _REAL_GENERATE(
            target,
            profile,
            family=family,
            components=components,
            into_existing=into_existing,
            options=options,
        )
    key = (absolute.name, profile, family, tuple(components), repr(options))
    source = _ENTRIES.get(key)
    if source is None:
        slot = _CACHE_ROOT[0] / f"{len(_ENTRIES):03d}" / absolute.name
        # copier runs ``git`` once per rendered file to sync the executable bit into the
        # destination's git index. The cache slot is never a git repository, where that step is
        # documented to be a no-op, so skipping the spawns cannot change the render
        # (test_render_cache compares cache output with an untouched render, byte for byte).
        with mock.patch.object(copier_main, "is_git_available", lambda: False):
            _REAL_GENERATE(
                slot, profile, family=family, components=components, options=options
            )  # raises exactly like a direct call; nothing is cached on failure
        _ENTRIES[key] = source = slot
        _STATS[0] += 1
    shutil.copytree(source, absolute, symlinks=True, dirs_exist_ok=True)
    _STATS[1] += 1
    return Project(absolute)


@pytest.fixture(scope="session", autouse=True)
def _render_cache(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[None]:
    """Install the cache for the whole session, before any module-scoped fixture renders."""
    if _CACHE_DISABLED:
        yield
        return
    _CACHE_ROOT.append(tmp_path_factory.mktemp("render-cache"))
    with pytest.MonkeyPatch.context() as patch:
        # ``agentready init`` (cli.main) imports the name directly; share the cache with it.
        patch.setattr(cli, "generate_project", _cached_generate)
        for item in request.session.items:
            module = getattr(item, "module", None)
            if getattr(module, "generate_project", None) is _REAL_GENERATE:
                patch.setattr(module, "generate_project", _cached_generate)
        yield
    _CACHE_ROOT.clear()


def pytest_terminal_summary(terminalreporter: Any, config: pytest.Config) -> None:
    renders, copies = _STATS
    if renders or copies:
        terminalreporter.write_line(
            f"render cache: {renders} real renders served {copies} project requests"
        )
