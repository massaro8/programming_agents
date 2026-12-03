"""Provider-aware doctor and reference checks (CI files follow the provider chosen at init)."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import pytest

from agentready.core.families import component_path
from agentready.detach.service import detach_project
from agentready.doctor.inspector import inspect
from agentready.doctor.references import (
    BITBUCKET_CI_PATHS,
    GITHUB_CI_PATHS,
    ci_optional_paths,
    find_reference_problems,
)
from agentready.render import ci_provider
from agentready.render.generator import generate_project
from agentready.render.options import InitOptions

BITBUCKET = "bitbucket-pipelines.yml"
GITHUB = ".github/workflows/ci.yml"
LAYOUTS = {
    "cf": {"family": "cloudformation"},
    "hy": {"family": "python", "components": ("cloudformation",)},
}
# Hybrid is generated with bitbucket and github only (hybrid none is covered by test_guided_init);
# generation and doctor runs are slow, so the matrix stays small.
CASES = [
    ("cf", "bitbucket"),
    ("cf", "github"),
    ("cf", "none"),
    ("hy", "bitbucket"),
    ("hy", "github"),
]
# Files that must exist for each (layout, provider): the chosen provider's CI file(s).
REQUIRED = {
    ("cf", "bitbucket"): (BITBUCKET,),
    ("cf", "github"): (GITHUB,),
    ("cf", "none"): (),
    ("hy", "bitbucket"): (BITBUCKET, GITHUB),  # Hybrid keeps the Python workflow always
    ("hy", "github"): (GITHUB,),
}


@pytest.fixture(scope="module")
def projects(tmp_path_factory: pytest.TempPathFactory) -> dict[tuple[str, str], Path]:
    base = tmp_path_factory.mktemp("providers")
    made: dict[tuple[str, str], Path] = {}
    for layout, ci in CASES:
        target = base / f"demo-{layout}-{ci}"
        generate_project(target, options=InitOptions(ci=ci), **LAYOUTS[layout])  # type: ignore[arg-type]
        made[(layout, ci)] = target
    return made


@pytest.fixture(scope="module")
def python_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("providers-py") / "demo-py"
    generate_project(target)
    return target


def _copy(source: Path, tmp_path: Path) -> Path:
    copy = tmp_path / source.name
    shutil.copytree(source, copy)
    return copy


def _failures(root: Path) -> dict[str, str]:
    return {f.check_id: f.message for f in inspect(root).findings if f.status.value != "PASS"}


@pytest.mark.parametrize(("layout", "ci"), CASES)
def test_intact_project_is_healthy_and_records_choice(
    projects: dict[tuple[str, str], Path], layout: str, ci: str
) -> None:
    root = projects[(layout, ci)]
    assert f'ci = "{ci}"' in (root / ".agentready/manifest.toml").read_text(encoding="utf-8")
    assert _failures(root) == {}
    for required in REQUIRED[(layout, ci)]:
        assert (root / required).is_file()
    manifest = tomllib.loads((root / ".agentready/manifest.toml").read_text(encoding="utf-8"))
    for absent in ci_optional_paths(manifest):  # non-chosen provider files are not rendered
        assert not (root / absent).exists()


@pytest.mark.parametrize(("layout", "ci"), [c for c in CASES if REQUIRED[c]])
def test_deleting_chosen_provider_file_is_unhealthy(
    projects: dict[tuple[str, str], Path], tmp_path: Path, layout: str, ci: str
) -> None:
    for required in REQUIRED[(layout, ci)]:
        root = _copy(projects[(layout, ci)], tmp_path / f"{required.replace('/', '_')}")
        (root / required).unlink()
        failed = _failures(root)
        assert "ownership.artifacts" in failed
        if required == GITHUB and layout == "hy" and ci == "bitbucket":
            continue  # Hybrid Python workflow: required, but not a provider-chosen file
        assert required in failed["ownership.artifacts"]


@pytest.mark.parametrize(("layout", "ci"), [c for c in CASES if c[1] in ("bitbucket", "github")])
def test_chosen_file_removed_from_manifest_too_is_still_unhealthy(
    projects: dict[tuple[str, str], Path], tmp_path: Path, layout: str, ci: str
) -> None:
    """Silently dropping the file and its manifest entry must not hide the lost provider."""
    required = (BITBUCKET if ci == "bitbucket" else GITHUB,)[0]
    root = _copy(projects[(layout, ci)], tmp_path)
    (root / required).unlink()
    manifest = root / ".agentready/manifest.toml"
    kept = [
        line
        for line in manifest.read_text(encoding="utf-8").splitlines(keepends=True)
        if f'"{required}"' not in line
    ]
    manifest.write_text("".join(kept), encoding="utf-8")
    failed = _failures(root)
    assert required in failed["ownership.paths"]
    assert f"'{ci}'" in failed["ownership.paths"]
    assert "repository.structure" in failed


def test_optional_sets_match_the_generator(tmp_path: Path) -> None:
    for hybrid in (False, True):
        for ci in ("bitbucket", "github", "none"):
            manifest: dict[str, object] = {
                "family": "python" if hybrid else "cloudformation",
                "initialization": {"ci": ci},
            }
            if hybrid:
                manifest["components"] = ["cloudformation"]
            excluded = ci_provider.excluded_files(ci, hybrid=hybrid)
            expected = {
                mapped
                for name in excluded
                if (mapped := (component_path(name) if hybrid else name))
            }
            assert (
                expected
                <= ci_optional_paths(manifest)
                <= {
                    *BITBUCKET_CI_PATHS,
                    *GITHUB_CI_PATHS,
                }
            )
            # nothing chosen is ever exempt
            chosen = {BITBUCKET: "bitbucket", GITHUB: "github"}
            for path, provider in chosen.items():
                if provider == ci and not (hybrid and path == GITHUB):
                    assert path not in ci_optional_paths(manifest)
                if hybrid and path == GITHUB:
                    assert path not in ci_optional_paths(manifest)


def test_unknown_metadata_falls_back_to_lenient_behaviour() -> None:
    everything = BITBUCKET_CI_PATHS | GITHUB_CI_PATHS
    assert ci_optional_paths(None) == everything  # detached or unreadable manifest
    assert ci_optional_paths({"family": "cloudformation"}) == everything  # older project
    assert ci_optional_paths({"family": "cloudformation", "initialization": {"ci": "x"}}) == (
        everything
    )
    hybrid_old = ci_optional_paths({"family": "python", "components": ["cloudformation"]})
    assert GITHUB not in hybrid_old and BITBUCKET in hybrid_old
    assert ci_optional_paths({"family": "python"}) == frozenset()  # pure Python: nothing exempt


def test_pure_python_project_is_unaffected(python_project: Path, tmp_path: Path) -> None:
    assert _failures(python_project) == {}
    root = _copy(python_project, tmp_path)
    (root / ".github/workflows/ci.yml").unlink()
    assert "ownership.artifacts" in _failures(root)


def _docs(root: Path, manifest: str, reference: str) -> Path:
    (root / ".agentready").mkdir(parents=True)
    (root / ".agentready/manifest.toml").write_text(manifest, encoding="utf-8")
    (root / "docs/agent").mkdir(parents=True)
    (root / "docs/agent/x.md").write_text(f"See `{reference}`.\n", encoding="utf-8")
    (root / "docs/infrastructure").mkdir(parents=True)
    return root


def test_references_follow_the_chosen_provider(tmp_path: Path) -> None:
    oidc = "docs/infrastructure/OIDC_BITBUCKET.md"
    github = _docs(
        tmp_path / "gh", 'family = "cloudformation"\n[initialization]\nci = "github"\n', oidc
    )
    assert find_reference_problems(github) == []  # Bitbucket not chosen: legitimately absent
    bitbucket = _docs(
        tmp_path / "bb", 'family = "cloudformation"\n[initialization]\nci = "bitbucket"\n', oidc
    )
    problems = find_reference_problems(bitbucket)
    assert [(p.kind, p.target) for p in problems] == [("missing-path", oidc)]
    gh_ref = _docs(
        tmp_path / "bb2", 'family = "cloudformation"\n[initialization]\nci = "bitbucket"\n', GITHUB
    )
    assert find_reference_problems(gh_ref) == []
    gh_missing = _docs(
        tmp_path / "gh2", 'family = "cloudformation"\n[initialization]\nci = "github"\n', GITHUB
    )
    assert [p.target for p in find_reference_problems(gh_missing)] == [GITHUB]
    python = _docs(tmp_path / "py", 'profile = "minimal"\n', GITHUB)
    assert [p.target for p in find_reference_problems(python)] == [GITHUB]


def test_detached_project_stays_lenient_and_does_not_crash(
    projects: dict[tuple[str, str], Path], tmp_path: Path
) -> None:
    root = _copy(projects[("cf", "github")], tmp_path)
    detach_project(root)
    assert not (root / ".agentready").exists()
    report = inspect(root)  # reports the missing manifest; must not raise
    assert not report.healthy
    assert find_reference_problems(root) == []
    # Without the manifest the choice is unknown: provider files stay optional references.
    assert ci_optional_paths(None) >= BITBUCKET_CI_PATHS
