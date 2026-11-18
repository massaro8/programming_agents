# CI/CD standard

Scope: `bitbucket-pipelines.yml` (Bitbucket rules below) and `.github/workflows/ci.yml`
(validation only). Rules marked *Bitbucket* do not apply to other CI providers.

## Step roles

| Role | Credentials | Image | Runs |
| --- | --- | --- | --- |
| Validation | none: OIDC token unset, static keys rejected, no `oidc`, no `deployment` | Python image pinned by digest; pinned cfn-lint; Guard verified by SHA-256 | `python scripts/project.py check`, then a clean-tree check |
| Deployment | `oidc: true` + `deployment: <env>` only | AWS CLI v2 image, exact version; installs nothing | `scripts/deploy.sh` (Bash + AWS CLI) |
| Read-only OIDC test | `oidc: true` + `deployment` | AWS CLI image | `scripts/deploy.sh --auth-only` |

Python, pip and validation tools stay in the validation step; deployment steps depend
only on Bash, coreutils and the AWS CLI shipped in their image.

## Mandatory rules

| ID | Rule |
| --- | --- |
| CI-01 | *Bitbucket*: no pipeline starts with a `trigger: manual` step. Fully manual work is a custom pipeline. |
| CI-02 | Every step running `deploy.sh` has `oidc: true` and `deployment` (a stage's `deployment` is inherited by its steps); no static AWS keys anywhere. |
| CI-03 | Images are pinned (deployment: exact tag or digest; validation: digest); OIDC steps install nothing. |
| CI-04 | Custom deploy pipelines compare `$BITBUCKET_BRANCH` (`[ ... ]`, `[[ ... ]]` or `case`) before deploying; an `echo` does not count (the engine also checks branch ↔ environment). |
| CI-05 | Reserved (custom allowed-values vs catalog; not implemented). |
| CI-06 | A credential-free validation step precedes the first deploying step of every pipeline that deploys. Validation is a step without `condition`, `oidc` or `deployment` whose script has the exact line `python scripts/project.py check` or `bash scripts/validate.sh`, outside the deploying step's `parallel` group. A step with `oidc` or `deployment` is deploying unless it only runs read-only engine modes. `pipe:` entries and imported pipelines cannot be verified and fail. |
| CI-07 | `bootstrap.sh` never appears in any pipeline (IAM bootstrap is an operator procedure). |

`python scripts/pipeline_check.py` enforces these IDs inside `project.py check`. Turning
off validation in CI is a project decision: change `VALIDATION_IN_CI` in
`scripts/pipeline_check.py` and record it in an ADR.

## Agent rules

- A push or merge to a branch mapped in `deployment/environments.conf` **is a deployment**.
  Do not push, merge or run deploying custom pipelines without explicit user authorization.
- IAM bootstrap never runs in an ordinary pipeline; it is an operator procedure
  (`docs/agent/standards/cloudformation.md`).
- Deployment-environment restrictions (who may run `cert`, required approvals) are CI
  settings outside the repository: document them, verify them, never assume them.

## Anti-patterns

- `pip install`/`curl` in an OIDC step; `latest` tags; validation steps with credentials.
- A branch pipeline whose first step is manual (Atlassian documents that the first step cannot be manual; the resulting behaviour is unspecified).
