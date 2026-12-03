# 0004 — Validation receipt, pinned OIDC trust and guided AWS setup

Status: Accepted

## Context
The deploy engine relied on a validation step defined in the same pipeline file, so a direct
run of `scripts/deploy.sh`, or a pipeline that skipped the step, reached AWS with unvalidated
templates. A reviewed change set was executed by ARN without checking its content. The OIDC
subject pattern accepted `{repository}:*`, which lets a step of any deployment environment, or
of no environment, assume the role. Environment stack prefixes could overlap (`prod`,
`prod-dr`), so one environment's role patterns covered the other's stacks and buckets.
`ExecuteChangeSet` has no `cloudformation:RoleArn` condition key.

## Decision
- The last stage of `python scripts/project.py check` writes `.validation/deploy-receipt.sha256`
  (SHA-256 of `stacks/catalog.conf`, `deployment/environments.conf` and every stack template).
  `scripts/deploy.sh` refuses preflight, plan and execute (and the pipeline aliases) without a
  receipt that covers and matches the current inputs. No variable disables it. The Bitbucket
  validation step publishes it as an artifact; `scripts/pipeline_check.py` CI-08 requires that.
- Executing a reviewed change set requires its stored template to equal the validated catalog
  template.
- The DeploymentRole trust pins exactly `{repository-uuid}:{deployment-environment-uuid}:*` and
  the workspace audience (template `AllowedPattern` and `scripts/bootstrap.sh`). It may create,
  execute and delete only change sets named `review-*`, reads planned templates, and is denied
  every non-read action on any `*-bootstrap` stack. S3 permissions of the ExecutionRole and the
  boundary are limited to buckets of this account (`aws:ResourceAccount`).
- Overlapping `<namespace>-<environment>-` prefixes are refused by the engine and the bootstrap.
- `scripts/bootstrap.sh status <env>` is a read-only setup plan; `provider <env>
  --authorize-create` creates the Bitbucket OIDC provider only when it is missing and never
  modifies an existing one.

## Verification
`tests/engine/run.sh` (receipt missing, stale, incomplete, malformed; forged change-set
template; overlapping prefixes; reserved stack name), `tests/bootstrap/run.sh` (subject and
audience patterns, provider reuse, status on empty and configured accounts), fixtures for the
new Guard rules.

## Consequences
A receipt is a binding, not a signature: whoever writes one by hand bypasses it deliberately.
Anyone able to run a step with `deployment: <env>` still obtains that environment's role, so
Bitbucket deployment permissions and branch restrictions remain required; the AWS role and the
boundary are the security boundary, not the pipeline file. Condition-key behaviour
(`cloudformation:ChangeSetName` with change-set ARNs, `aws:ResourceAccount` on S3) is verified
offline against documentation only and must be confirmed in a sandbox account.
