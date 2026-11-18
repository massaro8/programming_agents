# 0004 — Deploy-only Bitbucket CloudFormation pipeline

Status: Accepted; amended by [0006](0006-validated-pipeline-and-guarded-iam-bootstrap.md) (CI validation)

## Context
The user explicitly replaces W007's validation-only Bitbucket default with the generic
ASIA-style Bash/AWS CLI/OIDC pipeline, including branch and manual stack selection.
This supersedes ADR 0003 only for pipeline defaults and catalog trigger selection.

## Decision
CloudFormation and Hybrid share the same AWS CLI image, shallow clone, step anchors,
auto dev deployment, manually gated cert deployment, custom manual selection and OIDC-only
checks. The runner installs no Python, pip, uv, cfn-lint or Guard. Python remains in local
governance, Hybrid application checks and the unchanged GitHub validation workflow.
Catalogs accept an optional fifth auto/manual field, defaulting legacy rows to auto.
Initial configuration is empty and the sample stack is disabled.

No-argument and --manual deployment aliases select stacks deterministically, plan and
execute additions only. Modify changes require an independently reviewed exact change-set
ARN; removal, replacement and nested changes remain blocked. --auth-only makes only the
STS identity check. Operator IAM bootstrap and account permissions remain external.
Bitbucket forbids a manual first step, so cert checks its catalog offline first.

## Verification
Generated YAML parsing and anchor expansion for both families, fake AWS selection and
review-boundary regressions, source lint/type/map checks and packaged generation/doctor/detach.
No live AWS calls or deployments are part of qualification.

## Consequences
Branch names, deployment environments, OIDC roles and manual choices must be configured
by the owner. This pipeline does not run local validation; use scripts/validate.sh and
optionally the per-clone pre-push hook. Old real projects are never rewritten by this change.
