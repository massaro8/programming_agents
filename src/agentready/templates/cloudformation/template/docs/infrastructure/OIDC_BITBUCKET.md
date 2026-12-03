# Bitbucket Pipelines OIDC with AWS

Pipelines authenticate to AWS without stored keys: Bitbucket issues a short-lived OpenID
Connect (OIDC) token per step, and AWS exchanges it for temporary credentials of the
DeploymentRole. This guide explains which value goes where. The overall path is in
[START_HERE](../START_HERE.md); identities and commands are in [AWS_SETUP](AWS_SETUP.md);
errors are in [TROUBLESHOOTING](TROUBLESHOOTING.md).

Official sources: [Integrate Pipelines with resource servers using OIDC](https://support.atlassian.com/bitbucket-cloud/docs/integrate-pipelines-with-resource-servers-using-oidc/),
[Deploy on AWS using Bitbucket Pipelines OIDC](https://support.atlassian.com/bitbucket-cloud/docs/deploy-on-aws-using-bitbucket-pipelines-openid-connect/),
[Set up and monitor deployments](https://support.atlassian.com/bitbucket-cloud/docs/set-up-and-monitor-deployments/),
[Create an IAM OIDC provider](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html).
Atlassian menus change: if a label below differs, follow the first link.

## Procedure at a glance

Impact: **offline** touches nothing outside the repository; **read-only** reads AWS or Bitbucket;
**changes AWS** writes to the account (operator, explicit flag). `python scripts/setup_status.py`
shows which steps are still pending.

| # | Goal | Needs | Action | Impact | Expected result (verify) | Common error |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Read the Bitbucket identifiers | Pipelines enabled; repository admin | Repository settings > Pipelines > OpenID Connect: copy the Identity provider URL and the Audience | read-only | The URL contains your workspace slug; the audience is `ari:cloud:bitbucket::workspace/<workspace-uuid>` | [Wrong issuer](TROUBLESHOOTING.md#wrong-issuer) |
| 2 | Create the deployment environments | Step 1 | Repository settings > Pipelines > Deployments: one per row of `deployment/environments.conf`, same names | changes Bitbucket | Each environment appears in the dropdown of the example token; its UUID is shown there | [Incorrect environment](TROUBLESHOOTING.md#incorrect-environment-between-pipeline-and-trust) |
| 3 | Know the AWS account and region | Operator credentials (start with a sandbox account) | `aws sts get-caller-identity` | read-only | The account ID is the one you expect for the environment | [Wrong role ARN or account](TROUBLESHOOTING.md#wrong-role-arn-or-account) |
| 4 | Prepare the trust inputs | Steps 1 and 2 | Workspace slug in `stacks/bootstrap/deployment-identities.yaml`; export `BOOTSTRAP_OIDC_AUDIENCE` and `BOOTSTRAP_OIDC_SUBJECT` ([AWS setup](AWS_SETUP.md)) | offline | `bash scripts/bootstrap.sh check` and `python scripts/project.py check` pass | [Wrong subject](TROUBLESHOOTING.md#wrong-subject-wrong-repository-uuid-wrong-environment-uuid) |
| 5 | Create or reuse the IAM OIDC provider | Steps 3 and 4 | `bash scripts/bootstrap.sh status <env>`, then `bash scripts/bootstrap.sh provider <env> --authorize-create`; export the printed ARN as `BOOTSTRAP_OIDC_PROVIDER_ARN` | read-only, then changes AWS (once per account) | `status` shows `OK` for the provider and the three `BOOTSTRAP_OIDC_*` variables | [Provider already exists](TROUBLESHOOTING.md#provider-already-exists) |
| 6 | Create the IAM roles | Step 5 | `bash scripts/bootstrap.sh plan <env> --authorize-plan`, review the change set, then `apply` | changes AWS | Stack outputs `DeploymentRoleArn` and `ExecutionRoleArn` | [Incomplete bootstrap](TROUBLESHOOTING.md#incomplete-bootstrap) |
| 7 | Check the permissions | Step 6 | Nothing to attach: the template defines them; read the identity table in [AWS setup](AWS_SETUP.md) | read-only | `bash scripts/bootstrap.sh status <env>` shows no `BLOCKED` line | [AccessDenied](TROUBLESHOOTING.md#accessdenied) |
| 8 | Configure the Bitbucket variables | Step 6 | Deployments > the environment > Variables, see [Variables](#variables) | changes Bitbucket | Each environment lists its account, roles and `AWS_REGION` | [Wrong role ARN or account](TROUBLESHOOTING.md#wrong-role-arn-or-account) |
| 9 | Verify authentication | Step 8 | Run the custom pipeline `test-<env>-oidc` | read-only | Log: `OIDC identity verified; token lifetime left: <n> s; nothing deployed` | [Wrong audience](TROUBLESHOOTING.md#wrong-audience) |
| 10 | First validation | Project tools (`python scripts/project.py bootstrap`) | `python scripts/project.py check` locally; in Bitbucket the Validate step | offline | The receipt `.validation/deploy-receipt.sha256` is written; Validate is green | [Missing or stale receipt](TROUBLESHOOTING.md#missing-or-stale-validation-receipt) |
| 11 | Prepare the first deployment | Steps 9 and 10 | Enable one stack in `stacks/catalog.conf` and push to the environment branch ([START_HERE](../START_HERE.md) stage 7) | deploys | A `review-*` change set; add-only changes execute, others wait for review | [REVIEW_IN_PROGRESS](TROUBLESHOOTING.md#first-deployment-left-a-stack-in-review_in_progress) |

Issuer, audience and subject above are **Bitbucket-specific**; other CI providers use other
claims and this repository has no deployment adapter for them.

## The values

| Term | What it is | Where you find it | Goes into |
| --- | --- | --- | --- |
| Issuer (identity provider URL) | `https://api.bitbucket.org/2.0/workspaces/<workspace-slug>/pipelines-config/identity/oidc` | Repository settings > Pipelines > OpenID Connect (Identity provider URL) | The IAM OIDC provider URL, and the condition-key prefix of the trust policy (without `https://`) |
| Audience (`aud`) | `ari:cloud:bitbucket::workspace/<workspace-uuid>` | The same page (Audience) | The IAM provider client ID, `BOOTSTRAP_OIDC_AUDIENCE`, the `aud` condition |
| Repository UUID | Braced UUID of this repository, for example `{22222222-2222-2222-2222-222222222222}` | The example token payload on the OpenID Connect page (verify in the Bitbucket UI) | First part of `BOOTSTRAP_OIDC_SUBJECT` |
| Deployment environment UUID | Braced UUID of one deployment environment, for example `{33333333-3333-3333-3333-333333333333}` | The example token payload on the OpenID Connect page, after choosing the environment in its dropdown (verify in the Bitbucket UI) | Second part of `BOOTSTRAP_OIDC_SUBJECT` |
| Subject (`sub`) | `{repository-uuid}:{deployment-environment-uuid}:{step-uuid}`; the environment part exists only for steps that declare `deployment:`; braces are part of each UUID | Token claim | Trust condition `sub`, pinned to `{repository-uuid}:{deployment-environment-uuid}:*` |

The workspace slug is the first path segment of the repository URL
(`https://bitbucket.org/<workspace-slug>/<repository>`). It must replace
`REPLACE_WITH_WORKSPACE` in `stacks/bootstrap/deployment-identities.yaml` (the generator does it
with `agentready init --bitbucket-workspace <slug>`).

## Find the OIDC settings in Bitbucket

Open the repository, then More actions (the `...` item in the left sidebar), Settings, then
Pipelines, then OpenID Connect. The page shows the Identity provider URL and the Audience with
copy buttons, and an example token. Pipelines must be enabled for the repository
(Settings > Pipelines > Settings).

## Create the deployment environments

Repository settings > Pipelines > Deployments. Create one environment per entry in
`deployment/environments.conf`, with the **same names** (for example `dev` and `cert`) and a
type that matches the pipeline order: Test, then Staging, then Production. Environment types only
control ordering. A step is bound to an environment by `deployment: <name>` in
`bitbucket-pipelines.yml`. Deployment permissions that restrict who and which branches may
deploy to an environment are a Premium feature: configure them and verify them in the
Bitbucket UI.

## Create the AWS IAM OIDC provider

One provider per URL per account. Check first, create only if missing.

- **Script (recommended)**, with the audience exported:
  `bash scripts/bootstrap.sh provider <env> --authorize-create`. It creates the provider only when it
  is missing, reuses an existing one, and refuses to modify an existing provider that lacks the
  audience. It prints the ARN to export as `BOOTSTRAP_OIDC_PROVIDER_ARN`.
- **Console**: IAM > Identity providers > Add provider > OpenID Connect; Provider URL = the
  issuer; Audience = the audience.
- **CLI**:
  ```bash
  aws iam list-open-id-connect-providers
  aws iam create-open-id-connect-provider \
    --url https://api.bitbucket.org/2.0/workspaces/<workspace-slug>/pipelines-config/identity/oidc \
    --client-id-list 'ari:cloud:bitbucket::workspace/11111111-1111-1111-1111-111111111111'
  ```
  The thumbprint is optional: AWS verifies the identity provider's certificate with its trusted
  root CAs. To add an audience to an existing provider use
  `aws iam add-client-id-to-open-id-connect-provider` after review; it is shared account configuration.

The provider ARN has the form
`arn:aws:iam::<account-id>:oidc-provider/api.bitbucket.org/2.0/workspaces/<workspace-slug>/pipelines-config/identity/oidc`.

## The generated trust policy

`stacks/bootstrap/deployment-identities.yaml` gives the DeploymentRole a trust policy for
`sts:AssumeRoleWithWebIdentity` with the provider as `Federated` principal and two conditions
on the keys `api.bitbucket.org/2.0/workspaces/<workspace-slug>/pipelines-config/identity/oidc:aud`
and `:sub`:

- `aud`, **StringEquals**, the exact workspace audience.
- `sub`, **StringLike**, exactly `{repository-uuid}:{deployment-environment-uuid}:*`. Only the
  step UUID is a wildcard, so other repositories, other environments and steps without a
  deployment environment cannot assume the role.

Branch names are never used for trust: the pipeline also compares the branch, but AWS trust
rests on repository and deployment environment.

## Variables

Set the variables in the Bitbucket **deployment** settings of each environment (Repository
settings > Pipelines > Deployments > the environment > Variables). Mark role ARNs and account IDs
as you see fit; none is a secret credential, but none is committed to Git. The names come from
`deployment/environments.conf` (shown for an environment named `dev`).

| Name | Purpose | Level | Required | Example (placeholder) | How to verify |
| --- | --- | --- | --- | --- | --- |
| `DEV_ACCOUNT` | Expected 12-digit account ID | Deployment | Yes | `111111111111` | `test-dev-oidc` passes |
| `DEV_DEPLOYMENT_ROLE` | DeploymentRole ARN (bootstrap output `DeploymentRoleArn`) | Deployment | Yes | `arn:aws:iam::111111111111:role/<ns>/dev/ci/<generated-name>` | `test-dev-oidc` shows the assumed role |
| `DEV_EXECUTION_ROLE` | ExecutionRole ARN (bootstrap output `ExecutionRoleArn`) | Deployment | Yes | `arn:aws:iam::111111111111:role/<ns>/dev/cloudformation/<generated-name>` | Deploy plan step creates change sets |
| `AWS_REGION` | Region of the environment row | Deployment | Yes | `eu-west-1` | Region mismatch errors are explicit |
| `CFN_REVIEWED_IAM` | `yes` allows IAM capabilities in plans, only after reviewing IAM changes; IAM additions still need `execute-reviewed-<env>` | Deployment | Only for stacks with IAM resources | `yes` | Plan step passes the capability |
| `CHANGE_SET_ARN` | Exact change set to execute | Entered per run | Only for `execute-reviewed-<env>` | ARN of a `review-*` change set | The step runs `deploy.sh execute` |

Do not set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` or `AWS_PROFILE`:
the engine rejects inherited credentials. Operator-only `BOOTSTRAP_OIDC_*` variables are never
set in Bitbucket.

## Test the login

Run the custom pipeline `test-<env>-oidc` (Pipelines > Run pipeline > Custom). It runs
`bash scripts/deploy.sh --auth-only`: it assumes the DeploymentRole with the step token and checks
`sts get-caller-identity` against the expected account and role name. Success logs
`OIDC identity verified; token lifetime left: <n> s; nothing deployed` (the number only,
never the token). It proves authentication and identity only, not
least privilege. `bash scripts/deploy.sh inspect <env>` (pipelines from
`deployment/bitbucket-pipelines.yml.example`) reads stack status with read-only calls.

## Token handling

Token lifetime: Atlassian does not document it. Measured with `test-<env>-oidc` on 2026-12-03,
two environments: 2377 s and 2390 s left when the step ran, so roughly 40 minutes per step.
Keep long-running stacks in their own step.

Deployment steps declare `oidc: true` and `deployment: <env>`. `scripts/deploy.sh` writes the
token `BITBUCKET_STEP_OIDC_TOKEN` to a temporary file with mode 0600, points
`AWS_WEB_IDENTITY_TOKEN_FILE` and `AWS_ROLE_ARN` at it so the AWS CLI performs the exchange,
isolates the AWS config files, and removes the directory on exit. The token is never printed.
Do not enable shell tracing (`set -x`) in these steps. The validation step unsets the token
because it needs no AWS access.
