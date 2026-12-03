"""Generated operator documentation agrees with the engine (template sources, no rendering).

Regressions guarded here: Hybrid paths in docs/START_HERE.md (AR-CF-FINAL-003), log messages
quoted after the engine changed them, scripts, pipelines, stages and troubleshooting anchors
cited by the guides.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

import pytest

TEMPLATE = Path(str(resources.files("agentready.templates.cloudformation").joinpath("template")))
START_HERE = TEMPLATE / "docs/START_HERE.md.jinja"
GUIDES = [*sorted((TEMPLATE / "docs/infrastructure").glob("*.md")), START_HERE]
SETUP_STATUS = TEMPLATE / "scripts/setup_status.py"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_start_here_prefixes_every_infrastructure_path() -> None:
    text = _text(START_HERE)
    raw = re.findall(r"`(?:deployment|stacks|policies|templates|parameters|tests)/[^`]*`", text)
    assert raw == [], f"use {{{{ infra }}}} so Hybrid paths resolve: {raw}"


def test_quoted_oidc_log_message_matches_the_engine() -> None:
    engine = re.search(
        r'log "(OIDC identity verified[^"]*)"', _text(TEMPLATE / "scripts/deploy.sh")
    )
    assert engine is not None
    expected = engine.group(1).replace("${remaining:-unknown}", "<n>")
    for guide in GUIDES:
        for quoted in re.findall(r"`(OIDC identity verified[^`]*)`", _text(guide)):
            assert expected.startswith(quoted), (guide.name, quoted, expected)


@pytest.mark.parametrize("guide", [*GUIDES, SETUP_STATUS], ids=lambda path: path.name)
def test_cited_scripts_exist(guide: Path) -> None:
    for script in set(re.findall(r"scripts/([A-Za-z_]+\.(?:sh|py))", _text(guide))):
        candidates = (TEMPLATE / "scripts" / script, TEMPLATE / "scripts" / f"{script}.jinja")
        assert any(path.is_file() for path in candidates), (guide.name, script)


def test_cited_bootstrap_modes_exist() -> None:
    bootstrap = _text(TEMPLATE / "scripts/bootstrap.sh")
    for guide in [*GUIDES, SETUP_STATUS]:
        for mode in set(re.findall(r"bash scripts/bootstrap\.sh ([a-z]+)", _text(guide))):
            assert re.search(rf"\b{mode}\)", bootstrap) or f"== {mode}" in bootstrap, (
                guide.name,
                mode,
            )


def test_cited_pipelines_exist() -> None:
    pipelines = _text(TEMPLATE / "bitbucket-pipelines.yml") + _text(
        TEMPLATE / "deployment/bitbucket-pipelines.yml.example"
    )
    names = {
        re.sub(r"(sandbox|dev|cert)", "<env>", name)
        for name in re.findall(r"^\s{2,4}([a-z<>-]+):\s*$", pipelines, re.M)
    }
    for guide in [*GUIDES, SETUP_STATUS]:
        for cited in set(re.findall(r"`([a-z]+(?:-[a-z]+)*-<env>(?:-[a-z]+)*)`", _text(guide))):
            assert cited in names, (guide.name, cited, sorted(names))


def test_start_here_stages_cited_by_setup_status_exist() -> None:
    stages = set(re.findall(r"^## Stage (\d+)\.", _text(START_HERE), re.M))
    for stage in set(re.findall(r"START_HERE\.md stage (\d+)", _text(SETUP_STATUS))):
        assert stage in stages, stage


def _slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 _-]", "", heading.lower()).replace(" ", "-")


def test_troubleshooting_anchors_exist() -> None:
    anchors = {
        _slug(line.lstrip("#").strip())
        for line in _text(TEMPLATE / "docs/infrastructure/TROUBLESHOOTING.md").splitlines()
        if line.startswith("#")
    }
    for guide in GUIDES:
        for anchor in re.findall(r"TROUBLESHOOTING\.md#([a-z0-9_-]+)", _text(guide)):
            assert anchor in anchors, (guide.name, anchor)
