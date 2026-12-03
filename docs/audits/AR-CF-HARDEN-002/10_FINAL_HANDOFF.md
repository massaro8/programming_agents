# AR-CF-HARDEN-002 — 10 · Final handoff

## State

- Branch `ar-cf-kt-001-cloudformation-hardening`, base `83197eb`; all changes **uncommitted**
  (no commit, push or merge performed). No AWS call, no other repository touched.
- Main entry points changed: `agentready init` options (`src/agentready/cli.py`,
  `render/options.py`, `render/ci_provider.py`, `render/generator.py`); generated profile
  (`src/agentready/templates/cloudformation/template/`): `scripts/deploy.sh`, `cfn_lib.sh`,
  `bootstrap.sh`, `template_checks.py`, `pipeline_check.py`, `stacks/bootstrap/deployment-identities.yaml`,
  `policies/security.guard`, `workload.guard`, tests and docs. ADRs: AgentReady 0007, template 0004.

## How to continue

1. Read `00_EXECUTIVE_SUMMARY.md`, then `01` (findings H2-*) and `09` (R2-*, R3-*).
2. Verify: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`,
   `uv run pytest -q` (≈75 min on Windows), and `bash docs/audits/AR-CF-HARDEN-002/evidence/e2e_scenarios.sh <scratch> <cfn-guard>`.
3. Open follow-ups (not done here): R2-F8 bootstrap.guard tightening (RoleArn value form,
   ChangeSetName requirement, boundary Resource scope, literal `sub`); R3-F4 provider-keyed
   doctor exemptions; R3-F9 move pipeline generation beside the template; shellcheck in the
   validation step; digest-pinned deploy image; GitHub deployment adapter (needs a real runner).

## Sandbox verification plan (NOT executed)

Run only in a dedicated sandbox account, with explicit authorization for each write phase.
Estimated cost: near zero (IAM, CloudFormation and an empty S3 bucket; delete within the day).

| Phase | Kind | Steps | Proves |
| --- | --- | --- | --- |
| 0 | Read-only | `aws sts get-caller-identity`; `bash scripts/bootstrap.sh status sandbox` | operator identity, empty-account plan |
| 1 | Write (explicit) | `bootstrap.sh provider sandbox --authorize-create`; run again | provider created once, then reused (idempotency) |
| 2 | Write (explicit) | `bootstrap.sh plan` → review → `apply` | bootstrap template accepted by IAM (`aws:ResourceAccount`, `ChangeSetName` conditions), termination protection |
| 3 | Read | Bitbucket: `test-sandbox-oidc`; decode one token in a throw-away step without printing it in full (claims only) | real `sub`/`aud` shape, assumed role and account |
| 4 | Negative | trigger the same pipeline from a step **without** `deployment:` and from a second deployment environment | STS denies other environments and non-deployment steps |
| 5 | Write (explicit) | enable `artifact-storage` for sandbox; push | receipt artifact reaches deploy step; CREATE change set; `RoleARN` visible on `REVIEW_IN_PROGRESS`; add-only execution; bucket created with the controls |
| 6 | Negative | with DeploymentRole credentials: `create-change-set` without `--role-arn`; with a name not `review-*`; `execute-change-set` of an operator-created change set; any action on `*-bootstrap` | each AccessDenied (condition-key evaluation, including ChangeSetName when an ARN is passed) |
| 7 | Negative | ExecutionRole path: template creating a role without boundary, bucket policy for another account, `PutObject` to a bucket of another account from a workload role | IAM denies (boundary, `aws:ResourceAccount`) even if Guard were bypassed |
| 8 | Reviewed | a Modify change set via `execute-reviewed-sandbox` with the exact ARN; same ARN after editing the template | template binding refuses the edited case |
| 9 | Cleanup (explicit) | empty and delete the bucket (Retain policy → manual), delete catalog stacks, disable termination protection and delete the bootstrap stack, delete the provider if created only for the test | no residual resources |

Record each result with request IDs; never store tokens or account identifiers in the repository.

## Known limits

No multi-stack atomicity; one region per environment; GitHub validation only; deployment
permissions in Bitbucket are an external prerequisite (Premium); condition keys and token
claims are documentation-verified only.
