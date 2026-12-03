"""Generate independent projects from the trusted bundled Copier template."""

from __future__ import annotations

import json
import keyword
import re
import tempfile
from contextlib import ExitStack
from importlib import resources
from pathlib import Path, PureWindowsPath

import copier

from agentready import __version__
from agentready.core.families import component_path, get_contract
from agentready.core.ownership import ArtifactOwnership, OwnershipClass
from agentready.core.project import Project, ProjectPath
from agentready.render import ci_provider
from agentready.render.options import InitOptions, OptionsError

_NAME_RE = re.compile(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*\Z")


class GeneratorError(ValueError):
    """A user-correctable project generation error."""


def _validate_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise GeneratorError("target name must be lowercase ASCII with safe separators")
    if PureWindowsPath(name).is_reserved():
        raise GeneratorError("target name is reserved on Windows")
    package = name.replace("-", "_")
    if keyword.iskeyword(package) or not package.isidentifier():
        raise GeneratorError("target name does not produce a valid Python package")
    return package


def preflight(target: Path, *, into_existing: bool = False) -> None:
    """Check the target name and directory before any question is asked (writes nothing).

    The same rules apply again in ``generate_project``; this only lets the guided flow fail
    before the user answers questions that could not be used.
    """
    absolute = target if target.is_absolute() else Path.cwd() / target
    _validate_name(absolute.name)
    if absolute.exists() and not absolute.is_dir():
        raise GeneratorError("target must be a directory")
    if not into_existing and absolute.is_dir() and any(absolute.iterdir()):
        raise GeneratorError(
            "target directory must be empty (choose a new directory, or --into-existing "
            "for a Git repository that contains only supported bootstrap files)"
        )


def generate_project(
    target: Path,
    profile: str | None = None,
    *,
    family: str = "python",
    components: tuple[str, ...] | list[str] = (),
    into_existing: bool = False,
    options: InitOptions | None = None,
) -> Project:
    """Generate an independent project from an explicit trusted bundled family."""

    if not isinstance(target, Path):
        raise TypeError("target must be a pathlib.Path")
    absolute = target if target.is_absolute() else Path.cwd() / target
    project = Project(absolute)
    name = project.path.name
    package = _validate_name(name)
    infrastructure = family == "cloudformation" or bool(components)
    if options is not None and not infrastructure:
        raise GeneratorError(
            "--ci, --bitbucket-workspace, --aws-region, --environments and --guided "
            "require --family cloudformation or --with cloudformation"
        )
    if infrastructure:
        try:
            options = _checked(options or InitOptions(), name)
        except OptionsError as exc:
            raise GeneratorError(str(exc)) from exc
    if any(
        path.is_symlink() or path.is_junction() for path in (project.path, *project.path.parents)
    ):
        raise GeneratorError("target and its ancestors must not be symlinks or junctions")
    if project.path.exists() and (project.path.is_file() or not project.path.is_dir()):
        raise GeneratorError("target must be a directory")
    if into_existing:
        from agentready.render.existing import ExistingInitError, initialize_existing

        if ".." in absolute.parts:
            raise GeneratorError("--into-existing requires a path without '..'; resolve it first")
        try:
            initialize_existing(
                project.path,
                lambda staged: generate_project(
                    staged, profile, family=family, components=components, options=options
                ),
            )
        except ExistingInitError as exc:
            raise GeneratorError(str(exc)) from exc
        return project
    if project.path.is_dir() and any(project.path.iterdir()):
        raise GeneratorError(
            "target directory must be empty (choose a new directory, or --into-existing "
            "for a Git repository that contains only supported bootstrap files)"
        )
    try:
        selected_profile = get_contract(family, profile, components=components)
    except ValueError as exc:
        raise GeneratorError(str(exc)) from exc
    skipped = _skipped_files(options, hybrid=bool(components)) if options else frozenset()
    plan = tuple(
        ArtifactOwnership(ProjectPath(Path(path)), cls)
        for cls, paths in selected_profile.ownership_paths(package).items()
        for path in paths
        if path not in skipped
    )
    ownership = {
        "project_owned": [
            str(item.path.path).replace("\\", "/")
            for item in plan
            if item.ownership is OwnershipClass.PROJECT_OWNED
        ],
        "shared": [
            str(item.path.path).replace("\\", "/")
            for item in plan
            if item.ownership is OwnershipClass.SHARED
        ],
        "generated": [
            str(item.path.path).replace("\\", "/")
            for item in plan
            if item.ownership is OwnershipClass.GENERATED
        ],
    }
    data: dict[str, object] = {
        "project_name": name,
        "distribution_name": name,
        "package_name": package,
        "profile": selected_profile.name,
        "family": family,
        "components": list(components),
        "generator_version": __version__,
        "ownership": ownership,
        "inventory_source": resources.files("agentready.core")
        .joinpath("inventory.py")
        .read_text(encoding="utf-8"),
    }
    for module in (
        "architecture_report",
        "local_paths",
        "skill_qa",
        "hooks",
        "continuity",
        "verification",
        "environment_contracts",
        "aws_inspection",
        "infrastructure_tools",
        "identifier_scan",
    ):
        data[f"{module}_source"] = (
            resources.files("agentready")
            .joinpath(f"{module}.py")
            .read_text(encoding="utf-8")
            .replace("from agentready.local_paths import", "from local_paths import")
        )
    data["reference_check_source"] = (
        resources.files("agentready.doctor").joinpath("references.py").read_text(encoding="utf-8")
    )
    for module in ("work_registry", "skill_check", "skill_routes", "context", "status"):
        source = (
            resources.files("agentready.templates.python")
            .joinpath(f"template/scripts/{module}.py")
            .read_text(encoding="utf-8")
        )
        if (family == "cloudformation" or components) and module == "skill_routes":
            source = source.replace(
                'FAMILY = "python"', f'FAMILY = "{"hybrid" if components else "cloudformation"}"'
            ).replace(
                'VERIFY_COMMAND = "uv run python scripts/project.py check"',
                'VERIFY_COMMAND = "python scripts/project.py check"',
            )
        data[f"{module}_source"] = source
    if options is not None:
        data.update(ci_provider.copier_data(options, name))
        # Templates that cite infrastructure paths from the repository root (docs/START_HERE.md).
        data["infrastructure_prefix"] = "infrastructure/" if components else ""
    with ExitStack() as stack:
        template = stack.enter_context(
            resources.as_file(resources.files(f"agentready.templates.{family}"))
        )
        try:
            copier.run_copy(
                str(template),
                project.path,
                data=data,
                defaults=True,
                overwrite=False,
                unsafe=False,
                skip_tasks=True,
                cleanup_on_error=True,
                quiet=True,
            )
        except Exception as exc:
            raise GeneratorError(f"project generation failed: {exc}") from exc
    if components:
        (project.path / "scripts/skill_routes.py").write_text(
            str(data["skill_routes_source"]), encoding="utf-8"
        )
        _render_component(project.path, data, skipped)
    if options is not None:
        for relative in skipped:
            path = project.path / relative
            path.unlink(missing_ok=True)
            for parent in path.parents:
                if parent == project.path or any(parent.iterdir()):
                    break
                parent.rmdir()
        try:
            _customize(project.path, options, name, hybrid=bool(components))
        except ValueError as exc:
            raise GeneratorError(f"project customization failed: {exc}") from exc
    if family == "cloudformation":
        from agentready.doctor.infrastructure import render_map

        (project.path / "docs/generated/CODEBASE_MAP.md").write_text(
            render_map(project.path), encoding="utf-8", newline="\n"
        )
    return project


def _checked(options: InitOptions, project_name: str) -> InitOptions:
    """Re-validate options (programmatic callers) against the final project name."""
    from agentready.render.options import build_options

    return build_options(
        ci=options.ci,
        workspace=options.bitbucket_workspace,
        region=options.aws_region,
        environments=",".join(
            e.name if e.name == e.branch else f"{e.name}={e.branch}" for e in options.environments
        )
        or None,
        project_name=project_name,
    )


def _skipped_files(options: InitOptions, *, hybrid: bool) -> frozenset[str]:
    """Project-relative CI-provider files this choice does not render."""
    names = ci_provider.excluded_files(options.ci, hybrid=hybrid)
    if hybrid:
        return frozenset(mapped for name in names if (mapped := component_path(name)))
    return frozenset(names)


def _customize(root: Path, options: InitOptions, name: str, *, hybrid: bool) -> None:
    """Apply environment/workspace/CI choices and record them in the removable manifest."""
    ci_provider.apply_options(root, options, name, prefix="infrastructure/" if hybrid else "")
    manifest = root / ".agentready/manifest.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8") + ci_provider.initialization_table(options),
        encoding="utf-8",
        newline="\n",
    )
    pipeline = root / "bitbucket-pipelines.yml"
    if options.ci == "bitbucket" and options.environments_configured and pipeline.is_file():
        pipeline.write_text(
            ci_provider.customize_pipeline(
                pipeline.read_text(encoding="utf-8"), options.environments
            ),
            encoding="utf-8",
            newline="\n",
        )


_PIPELINE_INSTALL = "          - python -m pip install --no-cache-dir --disable-pip-version-check cfn-lint==1.57.2\n"  # noqa: E501
_PIPELINE_CHECK = "          - python scripts/project.py check\n"


def _hybrid_validate_step(text: str) -> str:
    """Hybrid project.py check needs uv: install a pinned uv and sync before the check."""
    if text.count(_PIPELINE_INSTALL) != 1 or text.count(_PIPELINE_CHECK) != 1:
        raise GeneratorError("bitbucket-pipelines.yml validate step anchors not found")
    text = text.replace(
        _PIPELINE_INSTALL,
        "          - python -m pip install --no-cache-dir --disable-pip-version-check "
        "cfn-lint==1.57.2 uv==0.9.29\n",
    )
    return text.replace(
        _PIPELINE_CHECK, "          - uv sync --locked --all-groups\n" + _PIPELINE_CHECK
    )


def _render_component(
    root: Path, data: dict[str, object], skipped: frozenset[str] = frozenset()
) -> None:
    """Render trusted component assets separately without overwriting base artifacts."""
    with (
        tempfile.TemporaryDirectory() as temporary,
        resources.as_file(resources.files("agentready.templates.cloudformation")) as template,
    ):
        component = Path(temporary) / "component"
        copier.run_copy(
            str(template),
            component,
            data=data,
            defaults=True,
            overwrite=False,
            unsafe=False,
            skip_tasks=True,
            quiet=True,
        )
        for source in component.rglob("*"):
            if not source.is_file():
                continue
            relative = source.relative_to(component).as_posix()
            destination = component_path(relative)
            if destination is None or destination in skipped:
                continue
            path = root / destination
            if path.exists():
                raise GeneratorError(
                    f"component artifact conflicts with Python artifact: {destination}"
                )
            path.parent.mkdir(parents=True, exist_ok=True)
            text = source.read_text(encoding="utf-8")
            if relative == "docs/agent/standards/official-documentation.md":
                text = (
                    "# Official documentation\n\n"
                    "Follow [the canonical documentation policy]"
                    "(../../agent/standards/official-documentation.md).\n"
                )
            for old, new in (
                ("docs/agent/", "docs/infrastructure/"),
                ("tests/fixtures/", "infrastructure/tests/fixtures/"),
                ("stacks/", "infrastructure/stacks/"),
                ("templates/", "infrastructure/templates/"),
                ("parameters/", "infrastructure/parameters/"),
                ("policies/", "infrastructure/policies/"),
                ("deployment/", "infrastructure/deployment/"),
            ):
                if not relative.startswith(
                    ("tests/engine/", "tests/bootstrap/")
                ) and relative not in (
                    "stacks/catalog.conf",
                    "docs/infrastructure/ENGINEERING.md",
                    "docs/START_HERE.md",
                    "scripts/cfn_lib.sh",
                    "scripts/deploy.sh",
                    "scripts/validate.sh",
                    "scripts/bootstrap.sh",
                    "scripts/infrastructure_checks.py",
                    "scripts/fixture_check.py",
                    "scripts/template_checks.py",
                    "scripts/pipeline_check.py",
                    "scripts/environment_contracts.py",
                    "scripts/aws_inspection.py",
                    "scripts/setup_status.py",
                    "scripts/infrastructure_tools.py",
                ):
                    text = text.replace(old, new)
            if relative == "bitbucket-pipelines.yml":
                text = _hybrid_validate_step(text)
            if relative == "docs/ARCHITECTURE.md":
                text = text.replace("(infrastructure/ENGINEERING.md)", "(ENGINEERING.md)")
            if relative == "README.md":
                text = text.replace("(docs/infrastructure/ENGINEERING.md)", "(ENGINEERING.md)")
            path.write_text(text, encoding="utf-8", newline="\n")
    workflow = root / ".github/workflows/ci.yml"
    ignore = root / ".gitignore"
    ignore.write_text(
        ignore.read_text(encoding="utf-8") + ".tools/\n.validation/\n", encoding="utf-8"
    )
    infrastructure_ci = (
        resources.files("agentready.templates.cloudformation")
        .joinpath("template/.github/workflows/ci.yml")
        .read_text(encoding="utf-8")
    )
    install = infrastructure_ci.split("      - run: python -m pip install", 1)[1].split(
        "      - run: python scripts/project.py verify", 1
    )[0]
    workflow.write_text(
        workflow.read_text(encoding="utf-8").replace(
            "      - run: uv sync",
            "      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0\n"
            "        with:\n"
            "          python-version: '3.12'\n"
            "      - run: python -m pip install" + install + "      - run: uv sync",
        ),
        encoding="utf-8",
    )
    manifest = root / ".agentready/manifest.toml"
    manifest.write_text(
        'family = "python"\ncomponents = ["cloudformation"]\n'
        + manifest.read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    config = root / "docs/verification.json"
    settings = json.loads(config.read_text(encoding="utf-8"))
    settings["components"] = ["cloudformation"]
    settings["required_stages"]["default"] += [
        "environment contracts",
        "cfn-lint",
        "Guard",
        "negative fixtures",
        "stack catalog",
        "shell syntax",
        "engine tests",
        "template checks",
        "pipeline",
        "bootstrap tests",
    ]
    settings["required_stages"]["DOCS"] = settings["required_stages"]["default"]
    config.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    from agentready.skill_qa import claude_view

    for canonical in (root / ".agents/skills").glob("*/SKILL.md"):
        (root / f".claude/skills/{canonical.parent.name}/SKILL.md").write_text(
            claude_view(canonical.read_text(encoding="utf-8"), canonical.parent.name),
            encoding="utf-8",
        )
    from agentready.doctor.infrastructure import inventory

    map_path = root / "docs/generated/CODEBASE_MAP.md"
    map_path.write_text(
        map_path.read_text(encoding="utf-8")
        + "\n## Infrastructure files\n\n"
        + "".join(
            f"- `{path}`\n"
            for area in ("infrastructure/", "docs/infrastructure/")
            for path in sorted(inventory(root, composed=True))
            if path.startswith(area)
        ),
        encoding="utf-8",
    )
    agents = root / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8") + "\n## Infrastructure component\n\n"
        "Read [infrastructure guidance](docs/infrastructure/index.md) for CloudFormation changes.\n"
        "Infrastructure assets live under `infrastructure/`; use the shared repository tools.\n",
        encoding="utf-8",
    )
