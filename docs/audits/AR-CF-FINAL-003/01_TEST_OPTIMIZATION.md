# AR-CF-FINAL-003 / 01 - Test suite optimisation and verification tiers

Scope: make the AgentReady suite fast to verify locally with explicit tiers, without weakening or
skipping any test. Windows 11, Git Bash, Python 3.12, 14 logical cores, no pytest-xdist. Nothing was
committed or pushed; no AWS was touched; no runtime or dev dependency was added.

All numbers below were measured on this machine. Profiling was time-boxed, so the FULL suite
(466 tests collected) was deliberately **not** run end to end; no FULL duration is claimed.

## 1. Where the time goes (measured)

| Measurement | Result |
| --- | --- |
| One `generate_project` render, idle machine | python-minimal 23.4 s, python-service 22.5 s, cloudformation 40.7 s, hybrid 88.0 s (86 to 238 files) |
| `cProfile` of one python-minimal render (29.1 s) | 89 `git` child processes, about 13 s: copier calls `_sync_git_index_executable_bit` once per rendered file |
| Same render with that step skipped (n=2 each, idle) | 17.7-20.7 s before, 6.7-7.3 s after |
| Engine suite, per layout (given) | about 7.5 min each, two layouts |
| Process spawn cost in Git Bash (3 pytest streams running) | 0.13-0.15 s per external process; `python3` (WindowsApps alias) about 1.2 s per launch |

Baseline per-test timings (3 module groups run in parallel, per-test timestamps, 14 min cap; the
machine was contended, so absolute values are inflated, but baseline and optimised runs were
contended identically). Largest single tests, baseline:

| Test | Seconds |
| --- | --- |
| `test_existing_init::test_existing_repository_preservation[options2]` | 168 |
| `test_generated_project::test_qualify_independent_generated_project[*]` (3) | 143-171 each (idle FAST run) |
| `test_references::test_fresh_projects_have_no_reference_problems[python-None-components4]` (hybrid) | 118 |
| `test_bootstrap::test_opt_in_bootstrap_prepares_each_profile[*]` | 106-113 each (real `uv sync`) |
| `test_architecture_evolution_stress::test_functional_evolution_and_detached_repeatability` | 100 |
| `test_package_check::test_package_check_uses_temporary_isolated_wheel[*]` | 51-65 each (wheel build) |
| `test_evolution` checkpoint tests | 35-77 each (each rendered its own project) |

Static analysis: 310 of 466 tests render a project (`generate_project` or `agentready init`).
Measured on the 223-test "FAST plus rendering security" subset: 14 real renders served 39 project
requests, so about two thirds of renders there were repeated work. Windows pays most because of
per-file `git` spawns.

## 2. Optimisations applied (all in `tests/`, `pyproject.toml`, `scripts/`, CI)

1. **Immutable render cache** (`tests/conftest.py`). `generate_project` (in every test module and in
   `agentready.cli`) is wrapped by a session-scoped autouse fixture, installed before module-scoped
   fixtures. An identical request (target leaf name, profile, family, components, options) is
   rendered once into a private cache directory; each test receives its own `shutil.copytree` copy
   (`symlinks=True`). The cache tree is never handed to a test. Anything unusual (`into_existing`,
   non-empty or non-directory target, links, `..`, relative oddities) goes straight to the real
   generator, so error-path tests keep exercising the real code; failed renders are never cached.
   `AGENTREADY_TEST_NO_RENDER_CACHE=1` disables it.
2. **No per-file `git` spawns while filling the cache.** The cache slot is a temporary directory,
   never a git repository, where copier documents that step as a no-op. Cuts a render by 60 %
   (see table above).
3. **Equivalence is itself tested.** `tests/test_render_cache.py` renders with the untouched
   generator and through the cache (different parent directories, same leaf name) and compares every
   file byte for byte, mutates a copy and checks the next copy is pristine, and checks generation
   errors are not hidden. Passes for python, cloudformation and (slow-marked) hybrid.
4. No test body was changed, no skip/xfail was added, no timeout was raised. (The `timeout=900`
   on the engine test was already raised before this work; it is left as found.)

Before/after, same 127 tests finished in both 14-minute, 3-stream runs (optimised run: cache
without optimisation 2, since that was added later):

| Module (tests compared) | Baseline s | Optimised s |
| --- | --- | --- |
| `test_evolution` (32) | 359 | 87 |
| `test_adversarial_boundaries` (16) | 294 | 75 |
| `test_init` (22) | 241 | 132 |
| `test_existing_init` (4) | 431 | 273 |
| `test_bootstrap` (8) | 360 | 250 |
| `test_official_documentation` (2) | 87 | 53 |
| `test_architecture_evolution_stress` (4) | 101 | 61 |
| `test_references` (11), `test_package_check` (3) | 299, 167 | 306, 171 (no shared renders; real work) |
| **Total, 127 common tests** | **2353** | **1412 (-40 %)** |

The optimised run also completed 176 tests in the same 840 s cap versus 127 for the baseline. Pass
counts: no failures in either run; the same symlink-privilege tests skipped in both. A later change
(session-level installation) moved module-scoped fixture renders into the cache too:
`test_guided_init` + `test_family_isolation` module-fixture setups fell from 46-53 s to about 20 s
(46 passed, 2 m 57 s, 10 real renders).

What does not benefit: tests whose time is real work (`uv sync` in bootstrap, wheel builds, the
generated project's own pytest, `into_existing` staging).

## 3. Markers and classification

Registered in `pyproject.toml` with `--strict-markers`:

| Marker | Assigned | Meaning |
| --- | --- | --- |
| `generated_project` | automatic (`tests/conftest.py`) | the test, same-module helpers or fixtures call `generate_project`, `cli.main(["init", ...])` or run `agentready init` in a subprocess |
| `security` | `pytestmark` in the module | security-boundary regressions: adversarial boundaries, cfn engine pipeline lint, bootstrap, guided init, identifier scan, AWS inspection, environment contracts, infrastructure tools, family isolation, CloudFormation fixtures (TLS regression), detach, verification receipts |
| `slow` | explicit | minutes each: engine suite, `test_qualify_independent_generated_project`, `test_formal_detach_no_lock_in_qualification`, bootstrap preparation, package-check wheel, existing-repository preservation, `test_composed_project`, evolution stress, hybrid cache-equivalence |
| `engine` | explicit | the generated bash engine suite (also `slow`) |

`requires_aws` was not introduced: no test needs AWS or credentials (all use the bundled simulator
or injected runners).

Collected counts (466 total): FAST 154; non-slow rendering tests 290 (`generated_project`, not slow);
`slow` 22 (20 plus the two engine tests, which carry both markers). `security` is orthogonal.

## 4. Tiers

| Tier | Command | Selection |
| --- | --- | --- |
| FAST | `uv run python scripts/test_tiers.py fast` | `ruff format --check`, `ruff check`, `mypy src`, then `-m "not slow and not engine and not generated_project"` (154 tests) |
| FOCUSED | `uv run python scripts/test_tiers.py focused [--base main] [--with-slow] [--with-engine]` | static checks, modules mapped from `git diff` against the merge base plus untracked files (explicit table in the script, unit-tested in `tests/test_tiers.py`), plus FAST. Engine and slow stay opt-in; the runner warns when engine files changed but the engine suite was not run |
| FULL | `uv run python scripts/test_tiers.py full` (or plain `uv run pytest`) | static checks, everything, codebase-map check |
| CI slice | `scripts/test_tiers.py shard <name>` / `check-shards` | see section 6 |

FAST and FOCUSED print that they are not equivalent to FULL, both at the start and in the summary.
Equivalent plain expressions: `pytest -m "not slow and not engine and not generated_project"`.
Security tests that render a project (about 70) are not in FAST because even cached each distinct
render costs 7-40+ s; they run in FOCUSED whenever a changed path maps to their module, and always
in FULL.

### Security controls by tier

* FAST (no render): pipeline lint CI-01..CI-08 and receipt publication (`test_cfn_engine_pipeline`),
  change-set query pinning, identifier scan unit tests (24), AWS inspection redaction/authorization,
  environment contracts, infrastructure-tools unit tests, verification receipts/expiry, lock and
  concurrent-write safety from adversarial boundaries, guided-init option validation (18),
  continuity.
* FOCUSED (mapped, rendering): adversarial junction/symlink/unicode boundaries, family isolation,
  guided-init generation, bootstrap stages, detach, TLS fixture inventory, identifier-scan script.
* Never excluded from FULL: all of the above, plus engine and slow.

## 5. Results

* FAST (final run, idle machine): ruff format 0.3 s, ruff check 0.2 s, mypy 1.4 s, pytest 23.0 s
  on 154 tests, 28.8 s in total (earlier FAST runs, taken before the generated-project qualification test and the CLI-subprocess
  unicode test were classified,  took 10 m 0 s and 1 m 54 s respectively, the latter under load). Result: 146 passed, 1 skipped (symlink privilege), 7 failed. The failures are
  all in `test_cfn_engine_pipeline`  (pipeline-lint tests, `test_rt_ci_baseline_passes` and six siblings): the
  uncommitted `scripts/pipeline_check.py` in the template tree adds a "needs a digest-pinned image"
  CI-03 rule that the tests' pipeline fixture does not satisfy. These are not caused by this work
  (they use no generator and no cache) and need the template owner or test owner to reconcile.
* FOCUSED: no realistic diff exists in this working tree (the whole branch is dirty, so the
  mapping selects every module). The floor measurement of "FAST plus every non-slow security
  test" (223 tests selected, 20 deselected with the pipeline module) took 15 m 53 s before the
  module-scoped-fixture fix; with that fix the 46-test guided-init/isolation subset improved by
  more than half. A small diff (for example one template script mapped to 1-3 modules) is expected
  to fit 5-10 min, but this was not measured.
* FULL: not run. CI changes were not executed (no push).

## 6. CI (`.github/workflows/ci.yml`)

FULL is preserved and parallelised. `permissions: contents: read` is unchanged; no shellcheck job.

* `static` (matrix: ubuntu 3.12, windows 3.12, ubuntu 3.14, as before): ruff format, ruff check,
  mypy, `check-shards`, `uv build`, codebase-map check.
* `tests` (same three platforms x 7 shards = 21 independent jobs): `unit`, `generated-0/1/2`
  (rendering tests split by a hash of the module name, `AGENTREADY_TEST_SHARD=i/3`, modules stay
  together so module fixtures and the cache keep locality), `slow`, `engine-standalone`,
  `engine-hybrid` (each engine layout in its own job, 7.5 min instead of 15 serially).
* `check-shards` collects every shard and fails if any test is in no shard or in two, so splitting
  cannot silently drop tests. Currently: unit 154, generated 105/37/148, slow 20, engine 1+1 = 466 of
  466 (verified locally). Shard sizes are uneven (by test count, not time); the hash split is balanced only roughly.
* No platform was dropped from the matrix. Windows remains the long pole (the engine layouts and the
  slow shard).

## 7. Engine suite: is Hybrid redundant, and what to optimise (proposals only)

`tests/engine/run.sh` builds a flat disposable project in `mktemp -d`, copies only
`scripts/cfn_lib.sh` and `scripts/deploy.sh` plus the bundled `aws-fake.sh`, and then drives about
86 `deploy.sh` invocations (`pass`/`fail`) against the simulator. Both layouts therefore run the
same cases against the same two scripts (the hybrid layout copies `deploy.sh` and `cfn_lib.sh`
verbatim to the root `scripts/`, see `families.component_path`); the only layout-dependent lines are the path discovery at
the top (`repo`, `scripts`). The Hybrid-specific behaviour, `deploy.sh`'s `cd infrastructure` and the
`infrastructure/` prefix in `verify_receipt`, is **not exercised by run.sh at all** (the work project
has no `infrastructure/` directory). Dropping the Hybrid engine run would lose little engine
coverage but also the path-resolution check, so both stay in FULL.

Proposals (not applied; the template is owned by another engineer):

1. **Add a real Hybrid mode and a small subset.** When `ENGINE_LAYOUT=hybrid`, build
   `$work/project/infrastructure/{stacks,deployment}` plus root `scripts/` and write the receipt with
   `infrastructure/`-prefixed paths; run only the receipt/prefix cases (missing, not covering a stack,
   changed after validation, plan passes) and skip the other ~80. Closes the actual coverage gap and
   would let the Hybrid CI job run about 1 min instead of 7.5 min.
2. **Parallelise independent cases.** `pass`/`fail` share one `$work` directory only for convenience;
   splitting into 4-6 groups run as background jobs, each with its own copy of `$work/project` and
   `MOCK_LOG`, then `wait`. Expected 3-4x wall-clock on a multi-core machine (14 logical cores here).
3. **Stop re-resolving Python in `aws-fake.sh`.** `changeset_json_query` tries `python3`, then
   `python`, then `py`, running `-c 'import sys'` first and `cygpath` twice per call, i.e. two
   interpreter launches per describe-change-set query. On this machine `python3` is the WindowsApps
   alias (about 1.2 s per launch under load). Cache the chosen interpreter and converted paths once
   (a file next to `MOCK_LOG`), drop the probe, prefer `python`. Saves about 2 launches per query
   across the 13 recorded change-set fixtures.
4. **Avoid recomputing the receipt per case.** `receipt()` runs `find | sort | sha256sum` for every
   `pass`/`fail` (86 times, about 4 processes each). Recompute only when `stacks/` or the
   deployment config changed (compare a stored checksum or use `[ file -nt receipt ]`). Estimated saving:
   about 340 process spawns at 0.13-0.15 s each, 45-50 s.
5. **Cut the `aws` wrapper cost** (product script, `cfn_lib.sh:66`): every call is a `$(...)`
   subshell plus `aws-fake.sh` plus `tr -d '\r'`, three processes per AWS call. In the simulator
   `tr` is only needed to undo CRLF the simulator itself adds; emitting plain LF in the fake for
   non-CRLF-sensitive operations and keeping CRLF only where a test needs it removes one of three
   spawns per AWS call (estimate, not measured) without changing production behaviour.
6. **Copier (product code, `src/`):** per-file `git` spawns cost about 45 % of a render on
   Windows. Calling `copier.run_copy` while `is_git_available` is true is only needed when the
   destination is a git repository; `generate_project` could skip it for fresh, non-git targets
   (for example by gating on the destination's `.git`). Not changed here (`src/` is out of scope);
   the test cache already avoids it.

## 8. Residual risks and not verified

* FULL was not run, so no FULL before/after duration exists and CI was not executed; the YAML was
  reviewed only by reading and `check-shards` locally.
* The 40 % comparison covers the 127 tests that finished in the baseline's 14-minute window, not the
  whole suite, and was taken under 3-way contention.
* `generated_project` detection is static (code objects of the test, same-module helpers, fixtures,
  `getfixturevalue` string constants). A test that renders only through a helper imported from
  another test module would be classed as non-rendering and land in FAST/`unit`; it would still run in
  FULL, only the tier cost would be misjudged. `check-shards` guarantees nothing is lost.
* The hash split is crude; if one `generated-N` shard stays the long pole in CI, adjust
  `GENERATED_SPLIT` in `scripts/test_tiers.py` and the CI matrix together.
* Cached renders assume rendering is a pure function of (leaf name, profile, family, components,
  options). That held byte for byte in `test_render_cache` (also across parent paths). A future
  template change that embeds timestamps, random values or absolute paths would be caught by that
  test.
* The seven failing pipeline-lint tests described in section 5 belonged to concurrent template work
  (CI-03 now requires a digest on OIDC steps); their fixture was updated to the pinned image and they
  pass (20/20).

## 9. Addendum by the coordinator (after this report was drafted)

All figures below are measured on the same Windows machine, on the final working tree unless noted.

| Item | Before | After | Notes |
| --- | --- | --- | --- |
| `fixture_check.py` (generated project) | 5 m 28 s (machine under load) | 1 m 07 s (same load), 20 s (unloaded) | One cfn-lint process costs about 37 s on this machine and the same for 1 or 5 files. All lint targets are now linted in one process, with findings attributed per file (`--format parseable`). Verdicts unchanged: a deliberately broken positive fixture still fails with E3001 |
| `infrastructure_checks.py` cfn-lint stage | one process per template | one process for all templates | Same failure semantics (any finding fails the stage) |
| FAST tier | 7 failures (pipeline fixture) | 34–35 s, all green | `uv run python scripts/test_tiers.py fast` |
| Engine suite (`run.sh`) | 4 assertions inert | effective | ShellCheck SC2251: `! grep -q …` alone never fails under `set -e`; now `… \|\| { echo …; exit 1; }`. The suite still passes, so no hidden regression was being masked |
| Hybrid engine coverage | not exercised | 4 receipt cases (correct prefix, receipt in `infrastructure/`, unprefixed paths, edited template) | Proposal 1, partially applied: the cases were added at the end of `run.sh` (≈2 s); they pass and fail when the prefix logic in `deploy.sh` is sabotaged. Both CI engine jobs still run the whole suite; restricting the Hybrid job to these cases (≈7 min saved per CI platform) remains a follow-up |
| Engine suite duration | ≈450–536 s under load | not re-measured after the last changes in isolation | It ran inside the smoke `project.py check`; see `00_FINAL_CLOSURE_REPORT.md` |

Proposals 2–6 of section 7 are not applied (follow-up). The FULL suite was not run in this session (budget rule).
