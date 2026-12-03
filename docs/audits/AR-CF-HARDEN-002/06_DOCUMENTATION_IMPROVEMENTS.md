# AR-CF-HARDEN-002 — 06 · Documentation improvements

Operational documentation lives in generated projects (template root
`src/agentready/templates/cloudformation/template/`, "T"). Audit reports do not duplicate it.

## Generated project

| File | Status | Content | Rendered when |
| --- | --- | --- | --- |
| `docs/START_HERE.md` | New (`.jinja`) | Ordered stages from generation to the first reviewed change set; every stage has AUTOMATICALLY GENERATED / MANUAL CONFIGURATION / OPTIONAL AUTOMATION / VERIFICATION / EXPECTED RESULT; reflects the chosen CI, environments, region, workspace | Always (content per `--ci`) |
| `docs/infrastructure/AWS_SETUP.md` | New | Operator vs pipeline permissions, account/region choice (incl. namespace uniqueness per account), IAM role matrix, service-role caveat, step-by-step bootstrap, where each variable comes from, verification, security model and residual risks | Always |
| `docs/infrastructure/OIDC_BITBUCKET.md` | New | Bitbucket UI path, issuer/audience/UUID/`sub` meaning and destination, deployment environments, IAM provider by console/CLI/`bootstrap.sh provider`, generated trust explained, variables table (name, purpose, example, level, required, verification), login test, token handling | `--ci bitbucket` only |
| `docs/infrastructure/TROUBLESHOOTING.md` | New | 19 problems, each SYMPTOM / POSSIBLE CAUSE / HOW TO VERIFY / HOW TO FIX / EXPECTED RESULT, using the engine's real messages; never "broaden permissions" | Always |
| `docs/infrastructure/ENGINEERING.md` | Edited | Setup prose replaced by links; receipt contract; change-set gate; contracts kept | Always |
| `docs/adr/0004-validation-receipt-and-pinned-oidc-trust.md` | New | Decision record for the receipt, trust pinning, change-set naming, prefixes, setup modes | Always |
| `AGENTS.md`, `README.md`, `docs/agent/index.md`, standards `iam.md`, `ci-cd.md` | Edited | Pointers to START_HERE/AWS_SETUP; facts aligned with code; provider-specific files cited by name only so links never break when the provider is not selected | Always |

Requested guide names mapped to existing structure (no redundant files): IAM_ROLE_MATRIX and
SECURITY_MODEL are sections of `AWS_SETUP.md`; DEPLOYMENT_GUIDE is `ENGINEERING.md`;
ARCHITECTURE is the existing `docs/ARCHITECTURE.md` plus the rendered report.

## AgentReady repository

- `docs/adr/0007-guided-initialization-and-direct-deployment-guard.md` (new).
- `docs/audits/AR-CF-HARDEN-002/` (this report set and `evidence/`).
- `docs/generated/CODEBASE_MAP.md` regenerated (it was already stale at `83197eb`, see 07).

## Documentation quality gates

| Gate | What it checks | Where |
| --- | --- | --- |
| `scripts/reference_check.py` (generated) / doctor `guidance.references` | Local links, cited paths, `python scripts/project.py <subcommand>` existence, across AGENTS.md, README, docs/agent, docs/infrastructure, skills | Every `project.py check` |
| Provider consistency | Provider-specific files are optional for the doctor; static docs never link a file that may be absent; START_HERE uses conditionals | `tests/test_guided_init.py`, `test_references.py`, e2e A/B/H |
| Summary paths | Every path in the init summary exists | `test_summary_mentions_only_existing_paths` |
| Identifier scan | No account IDs, keys, real-looking UUIDs (examples use repeated-digit placeholders) | Every `project.py check` |
| Placeholder | `REPLACE_WITH_WORKSPACE` blocks `bootstrap.sh plan` and is reported by `status` | bootstrap tests |

## Verified against the code

Every command in the new guides was checked to exist with the documented arguments (independent
review, 09). One mismatch found by the review (START_HERE described an auto-execution exception
the engine lacked) was fixed by implementing the exception (IAM/KMS/Lambda-permission additions
always wait for review) and correcting the wording.

## Not verified

Exact Bitbucket UI labels for environment UUIDs and the deployment-permissions page: the
guides tell the reader to verify them in the Bitbucket UI.
