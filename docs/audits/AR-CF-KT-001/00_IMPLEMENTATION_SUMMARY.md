# AR-CF-KT-001 — 00 · Implementation summary

## Objective

Turn the lessons of CF-AUDIT-001 (audit of a real project generated with the
CloudFormation profile) into permanent, verifiable capabilities of AgentReady, so that a
newly generated infrastructure repository does not repeat the same corrections.

## Baseline

- Repository `C:\z_personale\programming_agents`, branch `main`, HEAD `bcb5acb`, with
  substantial **pre-existing uncommitted work** (W008 deploy-only Bitbucket, W009 standards
  and architecture reports: ~38 modified and ~17 untracked files). It was preserved; nothing
  was committed, reset or stashed.
- Reference repository (read-only): `dev` @ `514fabd` (unchanged, verified at the end),
  `origin/dev` @ `2b4ed57` (18 commits ahead) read with `git show` only.
- Baseline tests: 65 passed, 3 skipped, 1 environmental failure (see 05).

## What was done

| Area | Result |
| --- | --- |
| Audit analysis | 10 documents read; 77 unique rules; review corrections R-01…R-21 applied; contradictions listed (01) |
| Matrix | 28 blueprint proposals classified with state, level, target and outcome (01) |
| IAM security | Type/trust-based Guard rules in three location-selected rule sets; allow-list bootstrap rules; resource-policy and Lambda-permission rules; template checks for what Guard cannot express (03) |
| Bootstrap | Shipped operator-mode deployment identities + guarded `bootstrap.sh` (preflight before plan and execute, change set bound to template and parameters, destructive changes refused) |
| CI/CD | Credential-free, digest-pinned validation step before every deploying Bitbucket step; Hybrid installs pinned uv; `pipeline_check.py` CI-01…07 |
| Deploy engine | Global parameter preflight (not atomicity); change-set gate tested on 13 recorded responses |
| Core | Reference doctor (core + generated stage), identifier scanner, Python-family isolation, `find_yaml_python` |
| Knowledge | Standards `cloudformation.md`, `iam.md`, `ci-cd.md`; security/testing/dependencies rewritten; AGENTS.md links them; `cloudformation-change` skill extended (no new skill); ADR 0006 (AgentReady), ADR 0003 (profile) |
| Verification | Fixture suite 6+52 covering 21 rules with clause IDs; bootstrap 59 tests; engine tests; 128 targeted pytest after fixes; full suite analysed; generated-project stress test 17/17; detach verified (05, 06) |
| Independent review | Security and general reviewers (07): 1 CRITICAL, 7 HIGH, plus MEDIUM/LOW; all CRITICAL/HIGH fixed and re-verified with the reviewers' own probes |

## Model routing actually used

| Role | Model | Use |
| --- | --- | --- |
| Lead, architecture, IAM/security design and implementation | Opus | decisions AD-01…07, Guard rules, bootstrap template/script, fixtures, integration, reports |
| Repository discovery (mechanical inventory) | Haiku | CLI, profiles, doctor, detach, template inventory |
| Knowledge analysis | Sonnet | rule registry, review corrections, contradictions, `origin/dev` comparison |
| Implementation | Sonnet ×3 | core doctor/scanner/isolation; engine preflight + change-set tests + pipeline; pipeline-lint hardening + Hybrid uv + reference scope + docs |
| Security review | Opus (separate agent) | 52 template and 14 pipeline probes |
| Independent final review | Opus (separate agent) | correctness, architecture, compatibility, docs, tests |

One implementer was interrupted by a usage limit and resumed; no other fallback occurred.

## Limitations and incidents

- No AWS or Bitbucket execution: IAM scoping, OIDC trust and AWS CLI output formats used by
  `bootstrap.sh apply` are verified against fakes only.
- The full suite was not re-run end-to-end after the last fixes; affected modules were.
- The gate is heavier (Windows: ~5 min `check`); bootstrap tests were reduced from 4–7 min to
  2.5 min on request.
- **Incident**: a line-ending normalization pass converted CRLF→LF in some files that were
  not part of this work (pre-existing user files, content otherwise identical; the repository
  uses `core.autocrlf=true`) and corrupted the untracked binary
  `docs/generated/architecture/index.pdf`. The PDF was re-printed with the same browser
  command from the unchanged `index.html` (valid PDF). Affected text files:
  `docs/PRODUCT_SPEC.md`, `docs/AGENTREADY_EVOLUTION_REPORT.md`,
  `docs/adr/0004-deploy-only-bitbucket.md`, `docs/verification/W008.json`,
  `docs/verification/W009.json`.
