# AR-CF-KT-001 — 08 · Final handoff

Compact state for a new session. Details: 01 (matrix), 03 (security), 04 (changes), 05/06
(evidence), 07 (review). Nothing is committed; the working tree also contains the user's
pre-existing uncommitted W008/W009 work.

## What changed

- **CloudFormation profile** now ships: type/trust-based IAM Guard rules in three rule sets
  selected by template location; `template_checks.py` (TPL-01…06); a guarded operator IAM
  bootstrap (`stacks/bootstrap/deployment-identities.yaml` + `scripts/bootstrap.sh`);
  a credential-free CI validation step before every deploying Bitbucket step plus
  `pipeline_check.py` (CI-01…07); a global parameter preflight in `deploy.sh`; change-set
  gate tests on recorded `describe-change-set` JSON; declared-rule fixtures with clause IDs
  and rule coverage; standards `cloudformation.md`, `iam.md`, `ci-cd.md`; ADR 0003.
- **Core**: reference doctor (`agentready doctor` + generated `reference_check.py`), identifier
  scanner (`identifier_scan.py`), family-aware `context` verify hint, removal of Python and
  `parameters/` residue from the CloudFormation profile, `find_yaml_python`.
- **AgentReady docs**: ADR 0006 (amends ADR 0004), changelog entry, README/ARCHITECTURE.

## Automatic controls in generated projects (`python scripts/project.py check`)

references · identifiers · template checks · pipeline · environment contracts · stack catalog
(rejects `stacks/bootstrap/`) · shell syntax · cfn-lint · Guard (security + workload |
bootstrap) · engine tests · bootstrap tests · negative/positive fixtures. In Bitbucket the
same `check` runs in the validation step before deployment.

## Audit problems now prevented

| Problem | Prevention |
| --- | --- |
| IAM rules bypassed by renaming (GAP-001) | type/trust selection; 52 negative fixtures incl. reviewer bypasses |
| Workload trust escalation (GAP-026) | IAM-05/06 on every role; WRK rules; no trust rewrites by the execution role |
| Bootstrap escalation (GAP-028) | allow-list `bootstrap.guard`; preflight before plan and execute; change set bound to template + parameters |
| Agent docs citing removed paths/commands (GAP-005) | reference doctor + gate stage; drift removed from templates |
| Manual first step (GAP-002) | validation step first; CI-01 |
| Partial deployment by unresolvable parameter (GAP-027) | global preflight (not atomicity) |
| Untested destructive gate (GAP-007) | recorded change-set JSON through the exact queries |
| Identifiers in the tree (GAP-013) | identifier scan in the gate and over AgentReady templates |

## Open points

- **AgentReady (deferred proposals)**: AR-P1-10 tool versions in receipts; AR-P2-01 protected
  stack skill; AR-P2-02 post-deploy protection check; AR-P2-03 Access Analyzer; AR-P2-06 SSM
  contract template; AR-P2-07 `Fn::GetStackOutput`/native pre-deployment validation (verify
  official docs first); AR-P2-08 S3 bootstrap delivery; CI-run bootstrap (5 identities) and
  external-repository identity pair; CI-05 (custom `allowed-values` vs catalog); static
  checks deferred from AR-P1-06 (EnvironmentName without Default, single extension, policy
  size budget, parameter-source check); artifact-hash handoff so `deploy.sh` can verify
  the validated commit itself; gate duration on Windows.
- **Known residual risks**: Guard cannot evaluate condition semantics; execution-role domain
  actions are an extension point (keep them explicit); Bitbucket semantics and AWS CLI
  outputs used by `bootstrap.sh apply` are verified against fakes only; doctor now scans
  more files, so repositories generated earlier may report real stale references.
- **ASIA repository (separate activity, not done here)**: type-based Guard rules and workload
  trust restriction (GAP-001/026); static check in its CI-run `bootstrap.sh` (GAP-028);
  `branches.cert` manual first step (GAP-002); remove the four exports of `ec2-role.yml`
  (GAP-003); AGENTS.md/standards still citing `parameters/` and `context --next` (GAP-005);
  real Identity Center group and user names in the tree and identifiers in history
  (GAP-013); validation only on `dev`, not on `cert`/custom pipelines.
- **Needs a real AWS sandbox**: bootstrap plan/apply (template/parameter comparison output
  format), IAM resource scoping of the deployment role, OIDC trust with a real Bitbucket
  token, stack policy/termination protection state, change-set behaviour on a real account.
