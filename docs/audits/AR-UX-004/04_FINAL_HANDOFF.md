# AR-UX-004 — 04 · Final handoff

**State:** LOCAL_VALIDATED · CI_PENDING (FULL runs in CI) · AWS not exercised (by design). Branch `ar-cf-kt-001-cloudformation-hardening`, base `83197eb`. Uncommitted, together with the earlier AR-CF work. No commit, push, deploy or AWS call.

## Tests on the final tree (Windows 11, offline)

| Command | Result | Time |
| --- | --- | --- |
| `uv run python scripts/test_tiers.py fast` (ruff format/check, mypy, 177 tests) | all PASS, 1 skipped | 19 s |
| Focused pytest (`-m "not engine"`): wizard, docs contract, guided init, setup status, references, doctor providers, composition, cfn standard, cloudformation, family isolation, init, existing init, detach, tiers | 175 passed, 3 skipped (Windows symlink privilege), 0 failed | 555 s |
| `docs/audits/AR-CF-FINAL-003/evidence/smoke.sh`: Bitbucket project, doctor, full `project.py check` (lint, Guard, 7+67 fixtures, engine, 94 bootstrap tests, pipeline, references, receipt), 7 negative cases, detach | 21 PASS / 0 FAIL (rerun after the second UAT fixes: 21 / 0, 392 s, `check` 334 s) | 401 s (`check` 346 s) |
| `setup_status.py` on the validated project and on its detached copy | local items CONFIGURED or LOCALLY_VALIDATED; AWS, CI variables, OIDC and first deployment PENDING | — |
| ShellCheck 0.10.0 on the profile scripts | clean | — |
| Codebase map | current | — |
| FULL suite | **not run locally** (rule); CI shards | — |

## Independent review (Opus, read-only)

0 CRITICAL, 0 HIGH. The 5 MEDIUM findings are all fixed:
- flag conflicts were detected only after the questions;
- `--profile` was ignored or rejected late;
- `--aws-region` without `--environments` failed late;
- the `--aws` verdict depended on shell-local variables;
- Hybrid `--ci none` wording and the CI fallback after detach.

LOW findings:
- **Fixed:** OIDC procedure order, Quick start reset on edit, Hybrid `deployment/` paths, "re-run init" wording, `git status` without git, Hybrid validation scope, the "NOT CONFIGURED" claim.
- **Preference:** the `--into-existing` banner, now neutral wording.

The reviewer confirmed:
- a guided run produces the same tree as the equivalent flags;
- no secret is printed or persisted;
- `--aws` is read-only;
- non-interactive behaviour is preserved.

## Open items (priority)

1. **MEDIUM**: a way to configure environments after a quick start that writes `environments.conf`, the pipeline entries and the workspace together. The generator logic exists in `render/ci_provider.py`; today `setup_status.py` detects mismatches (second UAT, H1). The second acceptance run (03) found 0 invalid references and 2 HIGH, both in this area; H2 is now detected.
2. **MEDIUM**: first-run validation takes about 6.5 min on Windows with little progress output (tool download, cfn-lint start-up). The FINAL-003 proposals on engine-suite speed still apply.
3. **LOW**: Hybrid `docs/infrastructure/ENGINEERING.md` keeps infrastructure-relative paths (excluded from rewriting by design; the reference checker resolves them). Align it with the other guides or state the convention at its top.
4. **LOW**: the namespace is truncated to 24 characters without a notice in non-interactive runs. The guided summary shows it.
5. **MEDIUM**: Python template. `project.py check` before `bootstrap` fails with a uv lockfile error instead of "run bootstrap first", and the README "Getting started" addresses the tool author (second UAT M3, M4).
6. **LOW/MEDIUM** (second UAT):
   - The Hybrid root README and AGENTS do not link `docs/START_HERE.md`.
   - The Hybrid GitHub workflow is labelled "Python checks" but also runs the infrastructure checks.
   - OIDC prerequisites are spread over three guides.
7. AWS and Bitbucket behaviour (provider, roles, token claims) remains a sandbox activity (AR-CF-FINAL-003 package).

## For the next session

- Run FAST, then FOCUSED, before any change. FULL runs in CI on push.
- Entry points: `src/agentready/render/wizard.py`, `render/next_steps.py`, `templates/cloudformation/template/scripts/setup_status.py`, `docs/START_HERE.md.jinja`.
