# AR-CF-KT-001 — 05 · Regression results

Environment: Windows 11, Git Bash 5.x, Python 3.12 (uv venv) / 3.13 (system), cfn-lint 1.57.2,
cfn-guard 3.2.1 (binary copied read-only from the reference repository's `.tools/bin`), no
AWS credentials used, no network calls to AWS. Every result below was executed in this
session; nothing is reported as PASS without a run. "Fake" = offline AWS CLI simulator.

## AgentReady repository

| ID | Requirement | Command | Result |
| --- | --- | --- | --- |
| BASE-0 | Baseline before changes | `uv run pytest -q -x` | 65 passed, 3 skipped, **1 failed** (`test_detached_project[minimal]`), stopped at first failure, 12m33s. The failure did not reproduce in isolation (passed in 4m16s) and did not recur in the final full run: environmental/timing |
| FULL-1 | Full suite on the final code | `uv run pytest -q` | 388 passed, 5 skipped (Windows symlink privileges), 4 failed, 1h16m. The 4 failures were analysed and fixed (below) |
| FULL-1a | DOCS verification stages | `test_cloudformation.py::test_documentation_verification_does_not_require_infrastructure_tools` | Failed by design change (DOCS verify now runs `references`, `identifiers`); expectation updated → passed |
| FULL-1b | Older-project compatibility | `test_evolution.py::test_legacy_manifest_and_skills_remain_accepted`, `test_report_integration.py::test_older_infrastructure_projects_remain_healthy[*]` | Simulations removed `official-documentation.md` but kept links to it; widened doctor flagged them. Simulations made faithful → 4 passed |
| FULL-2 | Affected modules after all fixes | `uv run pytest -q` on 11 modules (cfn_standard, composition, cloudformation, family_lifecycle, cfn_engine_pipeline, infrastructure_tools, report_integration, evolution, references, identifier_scan, family_isolation) | **128 passed**, 23m27s |
| STAT | Lint, format, types, map | `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run python scripts/generate_codebase_map.py --check` | All passed (166 files formatted; mypy 32 files; map current) |

Limitation: the full suite was not re-run end-to-end after the last fixes (1h16m on this
machine); the affected modules were (FULL-2) plus the four previously failing tests.

## Generated-project gate (CloudFormation, CLI-generated)

| ID | Requirement | Evidence | Result |
| --- | --- | --- | --- |
| RT-GEN-03 / GATE | Fresh project passes `python scripts/project.py check` unmodified | stress run (`evidence/stress_report.txt`) | exit 0; doctor healthy |
| RT-FIX-01/02 | Every negative fixture fails for its declared rule (and clause ID where declared); every Guard rule covered | `python scripts/fixture_check.py` | **6 positive + 52 negative passed; 21 Guard rules covered** |
| RT-GRD-01 | Admin role with arbitrary logical ID fails | fixtures `iam-admin-any-logical-id`, `review-*`; stress case 1 | fails `iam_inline_policies_least_privilege`, `iam_no_admin_managed_policies`, `iam_role_trust_restricted` |
| RT-GRD-02 | PassRole without `iam:PassedToService` fails | `iam-passrole-without-service` | fails IAM-02 |
| RT-GRD-04 | Workload role without boundary / execution role without Deny | `workload-role-without-boundary`, `bootstrap-execution-unbounded`, `review-bootstrap-any-boundary` | fail WRK-01, BST-05/06 |
| RT-GRD-05 | OIDC role without bootstrap-stack Deny / decoy Deny | `bootstrap-deployment-without-deny`, `review-bootstrap-decoy-deny` | fail BST-04 |
| RT-GRD-07 | `RoleName` on workload role | `workload-named-role` | fails WRK-02 |
| RT-GRD-08 | Trust to another account despite boundary | `trust-cross-account-with-boundary`; stress case 2 | fails IAM-05 |
| SEC-PROBES | Security reviewer's 52 template probes | re-run of reviewer corpus on final rules | all blocked except `b00` (shipped, expected pass) and `b11` (domain extension, accepted, see 07) |
| RT-BOOT-04 | Bootstrap escalation rejected before any AWS write | `tests/bootstrap/run.sh` | **59 passed, 0 failed**, 2m31s (real preflight in 6 cases, stubbed elsewhere with ordering assertions) |
| RT-BOOT-02 / GAP-033 | Apply refuses a change set with matching label but different template/parameters | same suite | refused, no `execute-change-set` |
| RT-ENG-01 | Gate on recorded `describe-change-set` JSON (13 shapes) | `tests/engine/run.sh` (in gate) | passed: only add-only and Modify `Replacement: False` (reviewed mode) accepted |
| RT-ENG-03/04 | AccessDenied and unresolvable later parameter stop before any change set | `tests/engine/run.sh`; stress case 11 | passed, zero `create-change-set` |
| RT-CI-01…07 | Pipeline lint | `tests/test_cfn_engine_pipeline.py` (19 tests) + 14 reviewer probe pipelines + reviewer `p1.yml` | all bypass pipelines fail with expected IDs; shipped CloudFormation and Hybrid pipelines pass |
| RT-DOC-01/02/04 | References, commands, subcommand `--help` | `tests/test_references.py` (15), `tests/test_family_isolation.py`; stress case 5 | passed for all five family/profile shapes, incl. Hybrid |
| RT-GEN-01/02 | No `parameters/`, no Python-family residue in CloudFormation profile | `tests/test_family_isolation.py` | passed |
| RT-SEC-01 | Identifier scan; value never printed | `tests/test_identifier_scan.py`; stress case 8; scan over `src/agentready/templates` | passed; templates clean |
| RT-DET-01 | Detach and autonomy | stress: `agentready detach`, then `check` with system Python and no AgentReady on path | detach exit 0, `.agentready/` removed, check exit 0, no `agentready` import |

## Not executed

| Test | Reason |
| --- | --- |
| RT-INT-01, any live AWS behaviour (OIDC token, IAM scoping, `get-template` text form) | No AWS account authorised; fakes only |
| Live Bitbucket run of the generated pipeline | Out of scope (no pipeline execution) |
| Linux CI timing of the gate | Not available in this environment |
