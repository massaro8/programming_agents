# 0002 — Bash/AWS CLI Bitbucket deployment steps

Status: Accepted; amended by [0003](0003-validated-pipeline-and-guarded-bootstrap.md) for CI validation.

## Context
Deployment steps need only Bash, coreutils and the AWS CLI, authenticate through OIDC and
select stacks from the catalog by branch and trigger.

## Decision
CloudFormation and Hybrid share the AWS CLI image, shallow clone, step anchors, automatic
dev deployment, manually gated cert deployment, custom manual stack selection and OIDC-only
checks. Deployment steps install nothing. Catalogs accept an optional fifth auto/manual
field, defaulting legacy rows to auto. Initial configuration is empty and the sample
stack is disabled.

No-argument and --manual deployment aliases select stacks deterministically, plan and
execute additions only. Modify changes require an independently reviewed exact change-set
ARN; removal, replacement and nested changes remain blocked. --auth-only makes only the
STS identity check.

## Verification
Offline engine tests with a fake AWS CLI; pipeline lint; no live AWS call.

## Consequences
Branch names, deployment environments, OIDC roles and manual choices must be configured
by the owner.
