# AR-CF-HARDEN-002 — 00 · Executive summary

**Scope:** the AgentReady CloudFormation profile (standalone and Hybrid). The work covered IAM/OIDC security, compliance with the official AWS/Bitbucket documentation, architecture, guided initialization, Bitbucket→AWS OIDC onboarding, documentation and tests. All changes are uncommitted on `ar-cf-kt-001-cloudformation-hardening`. No AWS operation was performed and no other repository was touched.

## Results

- **Security:** 13 baseline findings (H2-01…13): 9 fixed, 4 documented as organisational residuals. Two independent Opus reviews of the changed tree (R2, R3) raised 1 HIGH, 6 MEDIUM and several LOW findings. The HIGH (R2-F1, federated trust in catalog roles) is fixed with Guard WRK-06 plus TPL-04/06. The remaining MEDIUM findings are fixed or, for the cross-project prefix overlap, documented as a requirement. Main controls added:
  - Validation receipt (`.validation/deploy-receipt.sha256`), required by every deployment mode.
  - Execute bound to the validated template.
  - OIDC trust pinned to `{repo}:{env}:*` with UUID audience.
  - `ChangeSetName review-*` condition.
  - Deny on `*-bootstrap` stacks.
  - `aws:ResourceAccount` on S3 statements.
  - IAM/KMS/Lambda::Permission additions never auto-executed.
  - Guard NET-01, IMD-01, KMS-01, WRK-06.
- **Compliance:** matrix in `02` with official references and verification date. Every item is classified. NOT_VERIFIED items (for example, the Bitbucket deployment permissions page) are listed with an action.
- **Initialization:** `agentready init` accepts `--ci {bitbucket,github,none}`, `--bitbucket-workspace`, `--aws-region`, `--environments` and `--guided`. It works offline and adds no second CLI. Generated `docs/START_HERE.md`. Read-only `bootstrap.sh status`, and `provider --authorize-create` for creation only on explicit authorization.
- **Bitbucket OIDC:** documented procedure (`OIDC_BITBUCKET.md`, `AWS_SETUP.md`, `TROUBLESHOOTING.md`), trust generated from parameters, `test-<env>-oidc` pipeline. GitHub: validation only, with no deployment adapter, because it cannot be verified without a real runner.
- **Tests:** ruff, format and mypy clean; bootstrap 94/94; engine pass; fixtures 7+56 (25 rules); e2e 39/39. Targeted pytest on the modules touched: 90 passed plus 1 Hybrid lint defect that was found, fixed and retested (`07`). The full run on the final tree is **not completed** (see 07).

## Evaluation

The profile is substantially more robust, but it is **not production-ready**. The IAM condition evaluation (`ChangeSetName`, `aws:ResourceAccount`), the real Bitbucket token claims and the `get-template` behaviour have only been checked against the documentation and offline simulators. The sandbox plan in `10` must be executed first, along with the full test suite.
