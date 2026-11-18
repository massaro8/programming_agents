# 0003 — Credential-free CI validation and guarded IAM bootstrap

Status: Accepted

## Context
Local hooks are optional per clone and are bypassed in practice, so a commit can reach a
deployment step without validation. A permissions boundary limits what a role can do,
not who can assume it. IAM rules keyed on logical IDs are disabled by renaming a resource.
A bootstrap that changes deployment identities without a static check can escalate them.

## Decision
- Every pipeline that deploys starts with a validation step without OIDC, deployment
  environment or credentials (digest-pinned Python image, pinned cfn-lint, checksum-verified
  Guard, `python scripts/project.py check`). Deployment steps stay Bash/AWS CLI only.
  `scripts/pipeline_check.py` enforces it; `VALIDATION_IN_CI = False` requires a new ADR.
- Guard rules select IAM resources by type and trust; rule sets follow the template
  location (`policies/security.guard`, `workload.guard`, `bootstrap.guard`).
- Deployment identities live in `stacks/bootstrap/`, outside the catalog, and change only
  through `scripts/bootstrap.sh`, which runs the static preflight before planning and before
  executing, binds the change set to the planned template and parameters, and refuses
  destructive changes. Plan/apply review is the default; `deploy --authorize-deploy` skips
  the pause, not the checks.
- `scripts/deploy.sh` resolves the parameters of all selected stacks before the first
  change set.

## Verification
`python scripts/project.py check`: fixtures with declared rules, bootstrap and engine tests.

## Consequences
CI needs network access in the validation step. Legitimate cross-account or SAML trust
needs a reviewed rule change and an ADR. Who may run deployment environments is a CI
setting outside the repository and must be verified by the owner.
