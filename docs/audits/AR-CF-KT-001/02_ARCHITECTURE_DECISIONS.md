# AR-CF-KT-001 — 02 · Architecture decisions

Only decisions with architectural weight are listed. The durable record is
[ADR 0006](../../adr/0006-validated-pipeline-and-guarded-iam-bootstrap.md) (AgentReady) and
the generated project's ADR 0003; this page explains the reasoning and the alternatives.

## AD-01 — Layering of the transferred knowledge

| Level | What landed there | Why |
| --- | --- | --- |
| CORE (all families) | Reference doctor (`agentready/doctor/references.py`, also rendered as `scripts/reference_check.py`), identifier scanner (`agentready/identifier_scan.py` → `scripts/identifier_scan.py`), family-aware `context` verify hint, `find_yaml_python` | Applicable to any repository; reuses the existing `*_source` rendering, so generated copies are owned by the project and import nothing from AgentReady |
| PROFILE (AWS/CloudFormation) | Guard rule sets, `template_checks.py`, bootstrap template and script, engine preflight, change-set fixtures, standards `cloudformation.md`, `iam.md` | AWS semantics |
| CI PROVIDER (Bitbucket) | Validation step, `pipeline_check.py` (CI-01…06), `ci-cd.md` rules marked *Bitbucket* | GitHub Actions has different trigger semantics; the GitHub workflow keeps validation only |
| PROJECT (excluded) | ASIA names, account/UUIDs, Identity Center groups, Glue/SageMaker/Bedrock domains, `ec2-role.yml` exports, Python-only-on-dev scope | Not generalizable (CF-RULE-019, CF-RULE-049) |

## AD-02 — IAM rules by type and trust, fail-closed

- Problem: GAP-001 (rules gated by logical ID) and GAP-026 (boundary ≠ trust).
- Decision: select `AWS::IAM::*` by `Type`; classify bootstrap identities by trust
  (`Federated` → deployment role, `cloudformation.amazonaws.com` → execution role); AWS
  principals only as same-account intrinsic forms; anything not statically determinable fails.
- Probed facts (cfn-guard 3.2.1): `Action[*]` works on scalars and lists; a struct compared
  with a string is non-compliant (fail-closed for free); `Metadata.guard.SuppressedRules` is
  **ignored**; dynamic `Ref` → `Parameters` lookups are not expressible → `template_checks.py`
  (TPL-03/04) covers them.
- Exceptions: no name-based allowlist. A reviewed rule change + ADR + negative fixture.
- Rejected: per-name allowlists (the audit's failure mode); input-parameter allowlists for
  external principals (adds a second policy source without a current consumer).

## AD-03 — Rule sets selected by location

`stacks/bootstrap/**` → `security` + `bootstrap`; other `stacks/**` → `security` + `workload`;
fixtures declare their set. A template cannot opt out. The catalog loader rejects
`stacks/bootstrap/` rows, so a bootstrap template cannot be deployed by the pipeline and a
catalog template cannot escape the workload rules by moving into a `bootstrap` *name* — only
the directory counts, and that directory is never deployed by CI.

## AD-04 — Operator-mode bootstrap with three identities

- The audit's five-identity model exists because ASIA bootstraps *from CI* (bootstrap role +
  `dev-bootstrap` environment). AgentReady's contract keeps account IAM operator-owned, so
  the minimal correct set is: OIDC deployment role, execution role, workload boundary.
  CI-run bootstrap and the external-repository pair are deferred (AR-P1-01 partial).
- `bootstrap.sh`: configuration checks → static preflight (cfn-lint, Guard security +
  bootstrap, TPL checks) → STS account check → change set with a fingerprint of template +
  parameters in its description → change-set inspection. `apply` re-reads stack, status and
  fingerprint, re-runs the preflight, refuses Remove/Replace/Import/nested, executes and
  enables termination protection. GAP-033 (parameters not compared at apply) is closed by the
  fingerprint.
- Human review is a mode choice (`plan`/`apply` vs `deploy --authorize-deploy`), not a
  universal gate; the automatic checks are identical in both.
- Residual: the OIDC condition keys contain the workspace slug and cannot be parameters in
  CloudFormation; a placeholder is shipped and `plan` refuses until it is replaced.

## AD-05 — Validation before deployment in CI (supersedes ADR 0004 in part)

- Evidence: ASIA went deploy-only → validation reinstated (ADR 0011 at `origin/dev`), hooks
  unset in practice (CF-RULE-094), GAP-028 depends on unvalidated custom pipelines.
- Decision: validation step (no credentials, digest-pinned Python image) precedes every
  deploying pipeline, including `cert` and custom pipelines — broader than ASIA's `dev`-only
  scope, which the audit classified as a project preference. Deploy steps keep the official
  AWS CLI image and install nothing (CF-RULE-040/041). Image choice is per step role, not a
  universal "Amazon image" rule.
- Opt-out: `VALIDATION_IN_CI = False` in the project-owned lint + ADR.

## AD-06 — Preflight, not atomicity

Parameters of every selected stack are resolved before the first `create-change-set`
(GAP-027). Outputs of stacks created earlier in the same run come from a fail-closed static
scan of their `Outputs`. CloudFormation offers no multi-stack transaction; execution-time
failures remain an operational risk and are documented as such.

## AD-07 — YAML-dependent checks use the cfn-lint interpreter

Generated scripts are standard-library only, but pipeline and template checks need YAML.
PyYAML is already a dependency of the required cfn-lint, so `find_yaml_python` selects the
`.tools/.venv`/`.venv` interpreter, or the running one if it has PyYAML. No new dependency;
missing PyYAML is reported like a missing tool.
