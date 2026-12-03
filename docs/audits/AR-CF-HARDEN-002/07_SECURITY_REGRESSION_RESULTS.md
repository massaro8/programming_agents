# AR-CF-HARDEN-002 — 07 · Security regression results

All runs were local and offline on Windows 11 with Git Bash, Python 3.12 (uv) and cfn-guard 3.2.1. No AWS call was made. Offline AWS behaviour comes from the repository's CLI simulators (`tests/*/aws-fake.sh`). These are **mocks**: they test the scripts' logic, not IAM/STS evaluation.

## Baseline (HEAD `83197eb`, before changes)

| Command | Exit | Result | Duration | Notes |
| --- | --- | --- | --- | --- |
| `uv run pytest -q` on a `git archive` export of HEAD | 0 | 392 passed, 5 skipped, 0 failed | ≈75 min | The export removes contamination from the working tree. The 5 skips are platform/tool-dependent tests (symlinks/permissions on Windows, optional tools) |

## Final working tree

| Command | Exit | Result | Notes |
| --- | --- | --- | --- |
| `uv run ruff check .` | 0 | clean | |
| `uv run ruff format --check .` | 0 | clean | |
| `uv run mypy src` | 0 | "no issues found in 34 source files" | |
| `bash tests/bootstrap/run.sh` (generated project) | 0 | 94 passed, 0 failed | Includes status, provider, subject/audience UUID, overlap, two-environment status and privilege-escalation (`escalate.py`) tests |
| `bash tests/engine/run.sh` (generated project) | 0 | "Engine offline regression tests passed" | RT-ENG-05 receipt (missing, altered, incomplete, forged template), add-only refusal for IAM/KMS/Lambda::Permission, overlapping prefixes, reserved ids `bootstrap`/`*-bootstrap`, execute template binding |
| `python scripts/fixture_check.py` (generated project) | 0 | 7 positive and 56 negative fixtures; 25 Guard rules covered | New rules NET-01, IMD-01, KMS-01, WRK-06 each with a negative fixture; KMS positive in `valid-compute-baseline` |
| `bash evidence/e2e_scenarios.sh <scratch> <cfn-guard>` | 0 | 39 PASS / 0 FAIL | Scenarios A–H; output in `evidence/e2e_report.txt`; weaknesses noted in 08 |
| Targeted pytest (modules touched by the latest fixes) | see below | see below | |

### Targeted pytest run

Command: `uv run pytest -q -rfEs` on `test_cfn_standard`, `test_composition`, `test_cfn_engine_pipeline`, `test_guided_init`, `test_cloudformation`, `test_family_isolation`, `test_references` and `test_codebase_map`.

- First run: exit 1, **90 passed, 1 failed**, 0 skipped, 1893 s. The failure was `test_composition::test_composed_project`: ruff E501 in the Hybrid project on the TPL-04 message line in `scripts/template_checks.py` (130 > 100 columns). This was a real defect introduced by the hardening work.
- Fix: the message string was split onto two lines. `tests/test_composition.py` was rerun: exit 0, **2 passed**, 130 s. `ruff check`, `ruff format --check` (184 files) and `mypy src` are clean afterwards.

### Full suite on the final tree

A full run started before the last review fixes (R3). It was stopped at about 75% because its result would no longer describe the final tree. It had shown 2 failures, both `subprocess.TimeoutExpired` in `tests/test_cfn_standard.py::test_generated_catalog_engine_and_defaults` (on the 420 s limit of `tests/engine/run.sh`). The cause was the duration, not an assertion: the engine suite grew with the new tests. The limit was raised to 900 s, and the affected modules were rerun (above). **A complete full run on the final tree has not been executed** and should be done before committing (`uv run pytest -q`, ≈75–80 min on Windows).

## Security regression coverage (what each control is tested by)

| Control | Offline test | Real AWS verification |
| --- | --- | --- |
| Validation receipt required by every deployment mode | engine RT-ENG-05, e2e D/E, pytest CI-08 | sandbox phase 5 |
| Execute only the validated template | engine (forged template) | sandbox phase 8 |
| Add-only does not execute IAM/KMS/Lambda::Permission | engine | sandbox phase 5 |
| OIDC trust pinned on `{repo}:{env}:*`, UUID audience | bootstrap tests, TPL-04/06, Guard BST-* | sandbox phases 3–4 |
| ChangeSetName `review-*`, deny `*-bootstrap` | `escalate.py`, Guard | sandbox phase 6 |
| `aws:ResourceAccount` on S3 | `escalate.py`, template inspection | sandbox phase 7 |
| Catalog roles without federated trust | Guard WRK-06 + fixture | sandbox phase 7 |
| Prefix overlap | engine + bootstrap | n/a (local logic) |
