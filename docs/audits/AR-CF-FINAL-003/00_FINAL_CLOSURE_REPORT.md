# AR-CF-FINAL-003 — 00 · Final closure report

State: **LOCAL_VALIDATED · CI_PENDING · AWS_SANDBOX_PENDING**. Not RELEASE_VERIFIED: the FULL suite was not run (budget rule) and no AWS verification was performed.

## Baseline

- Branch `ar-cf-kt-001-cloudformation-hardening`, HEAD `83197eb`.
- Working tree: the uncommitted AR-CF-HARDEN-002 changes, plus this round's changes.
- CI provider of AgentReady itself: **GitHub Actions** (`.github/workflows/ci.yml`), not Bitbucket.
- HARDEN-002 left two things open: a full suite of about 75 min that was never completed on the final tree, and an engine test that hit the 420 s Windows timeout (raised to 900 s as a band-aid).

## Backlog closure

| ID | Problem | Status | Resolution / reason |
| --- | --- | --- | --- |
| R2-F8 | `bootstrap.guard` weaker than the template | **FIXED** | BST-03/06/07/08 tightened; new BST-09 (no Transform); review fixes F3-R1..R3; 11 new fixtures; mutation harnesses (02 §2, §8) |
| R3-F4 | Doctor CI exemptions not provider-aware | **FIXED** | Keyed on manifest `[initialization] ci`; documented fallbacks; 18 tests (`tests/test_doctor_providers.py`) |
| R3-F9 | Pipeline generation in core | **NOT_APPLICABLE (decided)** | `ci_provider.py` also owns provider selection, exclusions, summary and manifest metadata; splitting would reduce cohesion. Revisit when a second deploying provider exists (ADR 0007) |
| CI | ShellCheck missing | **FIXED** | ShellCheck 0.10.0 (pinned, via `shellcheck-py`) CI job on the profile's 8 Bash files, `--severity=warning`, clean. It revealed **4 inert security assertions** in the engine suite, now effective |
| CI | Deploy image not digest-pinned | **FIXED** | `aws-cli:2.37.10@sha256:3dacc5db…` (manifest-list digest read from the registry); CI-03 requires a digest on OIDC steps (regex); update procedure in the CI/CD standard |
| GitHub | Deployment adapter incomplete | **DEFERRED_WITH_REASON** | Kept explicitly *validation-only*: workflow `permissions: contents: read`, no `id-token`, actions pinned by SHA. A deploying adapter needs a real runner and AWS to verify |
| Testing | Suite too slow | **FIXED (local tiers) / CI_PENDING (FULL)** | FAST 34–35 s; render cache; cfn-lint batching (fixtures 5m28s → 1m07s loaded / 20 s idle); CI split into 7 shards × 3 platforms plus `check-shards` (466/466). See 01 |
| AWS | IAM condition keys unverified | **REQUIRES_REAL_AWS** (docs verified) | Service Authorization Reference JSON confirms Create (RoleArn + ChangeSetName) and Execute/Delete (ChangeSetName only). The simulation script is ready (`sandbox/readonly_checks.sh`) |
| AWS | Real Bitbucket OIDC claims | **REQUIRES_REAL_AWS** | `test-<env>-oidc`, now also logging the token lifetime |
| AWS | GetTemplate output | **REQUIRES_REAL_AWS** | Textual binding, fail-closed; byte fidelity of `Original` is pending (02 §5) |
| AWS | Credential lifetime | **FIXED (guard) + REQUIRES_REAL_AWS** | Token-lifetime check and explicit expiry messages; the CLI session-cache behaviour is unverified (02 §4) |
| Architecture | Prefix overlap across projects | **DOCUMENTATION_ONLY** | Organisational control (namespace registry / account per workload, SCP). Hyphen-free namespaces would break the default derivation |
| New | `docs/START_HERE.md` not reference-checked | **FIXED** | Found by the smoke negative case; added to scope plus regression test |
| New | Hybrid START_HERE cited wrong paths (`deployment/…`) | **FIXED** | Revealed by the scope fix; generator rewrites them to `infrastructure/deployment/…` |

## Decisions

- **Timeout:** the engine timeout is not raised further. The engine runs in its own CI shard per layout, and FAST/FOCUSED exclude it unless engine files change.
- **GitHub stays validation-only.** Its security is ensured by the absence of `id-token: write`, not by documentation.
- **Guard boundary:** only the account's ARNs prefixed by the project; `Resource: '*'` actions need a reviewed rule change and an ADR.
- **The 120 s token guard is conservative.** It may refuse an execution that a cached STS session could still complete. It never allows one that cannot be renewed.

## Tests (final tree unless noted; Windows 11, offline)

| Check | Result | Duration |
| --- | --- | --- |
| ruff format / ruff check / mypy (34 files) | clean | <3 s |
| ShellCheck 0.10.0, profile scripts plus sandbox/smoke scripts | clean (warning level) | — |
| FAST tier (`scripts/test_tiers.py fast`) | all green, 154 tests | 34–35 s |
| `tests/test_cfn_engine_pipeline.py` | 20 passed | 15–31 s |
| `tests/test_tiers.py` / scope test in `test_references.py` | 4 / 2 passed | <2 s |
| `fixture_check.py` | 7 positive + 67 negative, 26 rules | 20 s |
| Engine suite (`tests/engine/run.sh`) | passed (incl. Hybrid receipt and token tests) | 294 s |
| Bootstrap suite | 94 passed, 0 failed | 152 s |
| Guard mutation harnesses (own 23 + reviewer 26) | every bypass caught; shipped template passes | — |
| Generated project smoke (`evidence/smoke.sh`) | 23 PASS, 1 FAIL → fixed and rechecked (`evidence/smoke_report.txt`) | 582 s (`project.py check` 487 s) |
| Doctor/reference/guided-init/detach modules (R3-F4 agent) | 93 passed, 3 skipped (Windows symlink privilege); `test_doctor_providers` 18 passed | 1344 s + 685 s |
| `test_references`, `test_doctor_providers`, `test_guided_init`, `test_composition`, `test_cfn_standard` (not engine), after the last fixes | first run 72 passed, 5 failed (Hybrid, see below); after the fix, the 5 failing tests (12 parametrized cases) passed | 306 s + 111 s |
| **FULL suite** | **NOT RUN** (CI_PENDING) | — |

The 5 failures were caused by the START_HERE scope fix. In Hybrid projects the operator guide cited `deployment/environments.conf` 8 times, while the file is `infrastructure/deployment/environments.conf`: a real documentation bug for Hybrid users. The generator now prefixes these paths in the Hybrid `docs/START_HERE.md`. The existing fresh-project reference and doctor tests are its regression.

## Independent review

An Opus reviewer, read-only, worked from the code and facts without the implementer's conclusions. It reported 2 HIGH, 1 MEDIUM and 9 LOW findings:
- the 2 HIGH and the MEDIUM are fixed and covered by fixtures;
- 6 LOW are fixed;
- 3 LOW are accepted or documented (GetAtt target, detached-manifest leniency, the boundary limit for `Resource: '*'` actions);
- 1 LOW is open (no offline test for expiry during polling).

Details are in 02 §8. The reviewer judged the test-tier system sound: the cache never shares a tree, shards partition the suite exhaustively, and FAST/FOCUSED are labelled not equivalent to FULL.
