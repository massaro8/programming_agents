# Contributing

Start with `AGENTS.md`, `docs/ARCHITECTURE.md`, and `docs/ROADMAP.md`.

Principles:
- small scoped pull requests;
- behavior and acceptance before implementation;
- deterministic checks as evidence;
- no unrelated refactors;
- preserve no-lock-in and detachment invariants.

Install Python 3.12+ and uv, clone the repository, then run:

```bash
uv sync --locked --all-groups
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
uv run python scripts/generate_codebase_map.py --check
uv build
```

Tests run serially within one process, including generated-project and installed-wheel detach
qualification. Locally you can pick a tier (see "Testing tiers" below); CI always runs FULL, split
into parallel jobs.
CI covers Ubuntu/Windows on 3.12 and Ubuntu on 3.14. Windows symlink privilege skips are explicit;
junction tests retain deterministic alternate coverage. Linux jobs exercise symlink behavior.
Remote CI must actually pass before release. Support through GitHub issues is best effort.
See `docs/RELEASING.md` for version policy and the human publication procedure.

## Testing tiers

| Tier | Command | Scope | Equivalent to FULL? |
| --- | --- | --- | --- |
| FAST | `uv run python scripts/test_tiers.py fast` | ruff, mypy, tests that do not render a project plus security regressions, no `slow`/`engine` | No |
| FOCUSED | `uv run python scripts/test_tiers.py focused [--base main]` | static checks, tests mapped from changed files (`git diff` vs the merge base), plus FAST; `--with-slow` / `--with-engine` opt in | No |
| FULL | `uv run python scripts/test_tiers.py full` (or plain `uv run pytest`) | everything, as in CI | Yes |

FAST and FOCUSED are inner-loop aids; run FULL (or rely on CI) before merging. Markers (registered
in `pyproject.toml`, assigned in `tests/conftest.py`): `generated_project` (automatic, the test
renders a project), `security` (module-level `pytestmark` on security-boundary regressions),
`slow` and `engine` (explicit; the offline bash engine suite takes minutes per layout). Plain
expressions work too, e.g. `uv run pytest -m "not slow and not engine"`. Tests that call
`generate_project` or `agentready init` are served a private `copytree` copy of a once-per-session
render; set `AGENTREADY_TEST_NO_RENDER_CACHE=1` to force fresh renders. Details and measurements:
`docs/audits/AR-CF-FINAL-003/01_TEST_OPTIMIZATION.md`.
