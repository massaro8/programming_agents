# AR-CF-FINAL-003 — 03 · Implementation handoff

**State:** LOCAL_VALIDATED · CI_PENDING · AWS_SANDBOX_PENDING. All changes are uncommitted on `ar-cf-kt-001-cloudformation-hardening` (base `83197eb`, together with AR-CF-HARDEN-002). No commit, push, deploy or AWS call was made.

## Files changed in this round

| Area | Files |
| --- | --- |
| Guard and fixtures | `T/policies/bootstrap.guard`; `T/tests/fixtures/bootstrap-{rolearn-literal,execute-without-changeset-name,boundary-any-resource,boundary-without-account,boundary-attached-to-role,boundary-unanchored-resource,transform,execution-without-identity-deny,identity-deny-conditioned,stack-deny-conditioned,trust-literal-subject}.yaml` |
| Check speed | `T/scripts/fixture_check.py`, `T/scripts/infrastructure_checks.py` (one cfn-lint process) |
| Engine | `T/scripts/deploy.sh` (token lifetime, ShellCheck fixes), `T/scripts/bootstrap.sh` and `T/scripts/cfn_lib.sh` (ShellCheck), `T/tests/engine/run.sh` (effective assertions, token and Hybrid tests) |
| Pipelines | `T/bitbucket-pipelines.yml`, `T/deployment/bitbucket-pipelines.yml.example` (digest), `T/scripts/pipeline_check.py` (CI-03), `T/.github/workflows/ci.yml` (permissions, SHA pins), `src/agentready/render/generator.py` (Hybrid setup-python pin) |
| Doctor | `src/agentready/doctor/references.py`, `src/agentready/doctor/inspector.py`, `tests/test_doctor_providers.py`, `tests/test_references.py` |
| Test system | `tests/conftest.py`, `tests/test_render_cache.py`, `tests/test_tiers.py`, `scripts/test_tiers.py`, `pyproject.toml` (markers), markers in 20 test modules, `tests/test_cfn_engine_pipeline.py` and `tests/test_cfn_standard.py` (pinned image), `.github/workflows/ci.yml` (shards, ShellCheck, SHA pins), `CONTRIBUTING.md` |
| Docs | `T/docs/agent/standards/{ci-cd,iam}.md`, `T/docs/infrastructure/TROUBLESHOOTING.md`, `docs/adr/0007-…md`, `docs/generated/CODEBASE_MAP.md` |
| Audit | `docs/audits/AR-CF-FINAL-003/{00,01,02,03}_*.md`, `sandbox/readonly_checks.sh`, `evidence/{smoke.sh,smoke_mutate.py,smoke_report.txt}` |

`T` = `src/agentready/templates/cloudformation/template`.

## Available controls

```bash
uv run python scripts/test_tiers.py fast
```
```bash
uv run python scripts/test_tiers.py focused --base main --with-engine
```
```bash
uv run python scripts/test_tiers.py full
```
```bash
uv run python scripts/test_tiers.py check-shards
```
```bash
bash docs/audits/AR-CF-FINAL-003/evidence/smoke.sh <scratch-dir> <cfn-guard>
```

In a generated project:
- `python scripts/project.py check` (writes the deploy receipt);
- ShellCheck: `uvx --from shellcheck-py==0.10.0.1 shellcheck --severity=warning`, run from the template root.

## Closed / deferred

- **Closed:** R2-F8, R3-F4, ShellCheck, image digest, test speed (local), START_HERE reference scope, review F3-R1..R3 and six LOW findings.
- **Decided not to do:** R3-F9 (rationale in ADR 0007).
- **Deferred:**
  - GitHub deployment adapter (needs a runner and AWS);
  - the offline test for expiry during polling (F3-R7);
  - `run.sh` proposals 2–6 and a Hybrid-only engine shard (01 §7, §9);
  - cross-project isolation (organisational).

## Next steps (in order)

1. Run FULL: push a branch and let the CI shards run, or run `scripts/test_tiers.py full` locally (≈75 min). Without it the state stays CI_PENDING.
2. Review the diff and commit (not done here).
3. Sandbox: `sandbox/readonly_checks.sh` after bootstrap, then the live phases of AR-CF-HARDEN-002 `10_FINAL_HANDOFF.md`. In particular, measure the token lifetime (`test-<env>-oidc`) and the CLI session cache, and check that the image digest pulls on Bitbucket.
4. Only after 1–3: RELEASE_VERIFIED.
