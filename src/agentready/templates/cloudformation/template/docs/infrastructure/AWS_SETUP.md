# AWS setup: identities, bootstrap and security model

Audience: the operator who prepares an AWS account for pipeline deployments. The path from
generation to the first deployment is in [START_HERE](../START_HERE.md); the contracts are in
[ENGINEERING.md](ENGINEERING.md). Provider-specific OIDC steps are in the OIDC guide of your
CI provider (`OIDC_BITBUCKET.md`, generated only with `--ci bitbucket`). Deployment is
supported for Bitbucket Pipelines only; with `--ci github` or `--ci none` the engine is
present but there is no deployment adapter.

## Prerequisites

| Who | Needs | Why |
| --- | --- | --- |
| Operator (a person) | AWS CLI v2, Bash 4+, Python 3.12+ with the project tools (`python scripts/project.py bootstrap`) | Runs `scripts/bootstrap.sh` |
| Operator | Own **temporary** credentials for the target account (for example `aws login` or IAM Identity Center); never static keys in the repository | Creates the identities once |
| Operator | IAM: read and create OIDC providers (`iam:ListOpenIDConnectProviders`, `iam:GetOpenIDConnectProvider`, `iam:CreateOpenIDConnectProvider`); CloudFormation change sets on the `<ns>-<env>-bootstrap` stack; creation of the IAM roles and the managed policy defined by the bootstrap template (the stack has no service role, so your own permissions apply) | Bootstrap changes IAM |
| Pipeline | Nothing stored. It assumes the DeploymentRole through OIDC at run time | No long-lived secrets |

The operator is the only identity allowed to change the deployment identities. The pipeline can
never run the bootstrap (`bootstrap.sh` in a pipeline is rejected by the CI standard).

## Account and region choice

Separate AWS accounts per environment are recommended, especially for production, but not
mandatory. Several environments may share one account only if their stack prefixes
`<namespace>-<env>-` never overlap (for example `prod` and `prod-dr` in one namespace are
refused). The same applies **across projects**: IAM and stack patterns are
`<namespace>-<env>-*`, so two projects in one account must use namespaces where no
`<namespace>-<env>-` is a prefix of another project's (for example project `app` with `dev` and
project `app-dev` would overlap). Use a unique, hyphen-free namespace per account when several
projects share it. Each row of `deployment/environments.conf` fixes one region; there is no
fallback.
Every environment needs its own bootstrap stack, so its own set of three identities, in its
account and region. The IAM OIDC provider is per account: create it once and reuse it for every
environment of that account.

## Identity model

Role matrix (`<ns>` = namespace, `<env>` = environment):

| Identity | Purpose | Trust | Permissions | Boundary | Created when / by | Verification |
| --- | --- | --- | --- | --- | --- | --- |
| IAM OIDC provider | Lets the CI provider's tokens be accepted by the account | Token issuer URL and audience (client ID) | None by itself | n/a | Once per account, by the operator (`bootstrap.sh provider`, console or CLI) | `bash scripts/bootstrap.sh status <env>` |
| DeploymentRole, path `/<ns>/<env>/ci/` | Identity the pipeline assumes; orchestrates change sets only | The OIDC provider, `aud` StringEquals the workspace audience, `sub` StringLike `{repository-uuid}:{deployment-environment-uuid}:*` | Create change sets named `review-*` on `<ns>-<env>-*` stacks only with RoleArn = ExecutionRole; describe, get-template; execute and delete `review-*` change sets; pass **only** the ExecutionRole to CloudFormation; explicit Deny on any `*-bootstrap` stack; no IAM writes | none | `bootstrap.sh plan` and `apply`, by the operator | Pipeline `test-<env>-oidc` (authentication and identity only) |
| ExecutionRole, path `/<ns>/<env>/cloudformation/` | Service role CloudFormation uses for every catalog stack | Only `cloudformation.amazonaws.com` | S3 bucket configuration for `<ns>-<env>-*` buckets in this account; creates workload roles under `/<ns>/<env>/workload/` only with the WorkloadBoundary; cannot remove the boundary; cannot touch `ci/` or `cloudformation/` roles or the boundary | none | Same bootstrap stack | Guard rules BST-05, BST-06; change-set review |
| WorkloadBoundary (managed policy) | Allow-only ceiling for every workload role | n/a (not a role) | S3 objects of project buckets in this account and project log groups | n/a | Same bootstrap stack | Guard rule BST-07 |
| Workload roles, path `/<ns>/<env>/workload/` | Runtime identities of resources created by catalog stacks | Service principals or same-account principals; never federated identities (WRK-06) | Least-privilege inline policies, capped by the boundary | WorkloadBoundary required | Catalog stacks, by the pipeline through the ExecutionRole | Guard rules WRK-01 to WRK-06 |

The bootstrap stack `<ns>-<env>-bootstrap` has no service role (the operator's own permissions
apply) and gets termination protection. It is never in `stacks/catalog.conf` and never run by CI.
A boundary is a ceiling, not a grant, and does not limit who can assume a role.

### Why only the DeploymentRole may operate on the stacks

When a service role is attached to a stack, CloudFormation uses it for every later operation on
that stack, and other principals allowed to operate on the stack can use it **without
`iam:PassRole`** (AWS documents this as a privilege-escalation risk; see
[service roles](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-iam-servicerole.html)).
The ExecutionRole is powerful (it creates bounded roles), so the template gives the permission to
operate on `<ns>-<env>-*` stacks to the DeploymentRole alone, and only with the ExecutionRole as
service role. Do not grant `cloudformation:*` on these stacks to any other human or role. Stack
names cannot be restricted with a condition key, only through the stack ARN in the policy
`Resource`, which is what the template does.

## Step by step

Do this once per environment. Commands run in a Bash shell at the repository root with the
operator's temporary credentials active.

1. Confirm that the workspace slug is set in `stacks/bootstrap/deployment-identities.yaml`
   (the placeholder `REPLACE_WITH_WORKSPACE` must be gone) and that the environment exists in
   `deployment/environments.conf`.
2. Export the account ID variable named in `deployment/environments.conf` (a 12-digit number):
   ```bash
   export DEV_ACCOUNT=111111111111
   ```
3. Export the OIDC values obtained as described in the OIDC guide of your CI provider
   (audience, subject; the provider ARN comes from step 5):
   ```bash
   export BOOTSTRAP_OIDC_AUDIENCE='ari:cloud:bitbucket::workspace/11111111-1111-1111-1111-111111111111'
   export BOOTSTRAP_OIDC_SUBJECT='{22222222-2222-2222-2222-222222222222}:{33333333-3333-3333-3333-333333333333}:*'
   ```
4. Run the offline preflight and the read-only status plan:
   ```bash
   bash scripts/bootstrap.sh check
   bash scripts/bootstrap.sh status dev
   ```
   `status` prints one line per item: `OK`, `CREATE`, `MANUAL`, `VERIFY` or `BLOCKED`, and
   changes nothing.
5. Create the IAM OIDC provider if `status` says it is missing (it is reused when it exists, and
   the command refuses to modify an existing provider that lacks the audience):
   ```bash
   bash scripts/bootstrap.sh provider dev --authorize-create
   export BOOTSTRAP_OIDC_PROVIDER_ARN='<arn printed by the command>'
   ```
6. Plan, review, apply:
   ```bash
   bash scripts/bootstrap.sh plan dev --authorize-plan
   bash scripts/bootstrap.sh apply dev <change-set-arn> --authorize-execution <change-set-arn>
   ```
   `plan` prints the change set resources and the ARN. Review every IAM change before `apply`.
   `apply` re-runs the preflight, checks that the change set contains exactly this template and
   these parameters, executes it, and enables termination protection.
   `bash scripts/bootstrap.sh deploy dev --authorize-deploy` does plan and apply in one run with
   no pause for review; every automatic gate still applies, but prefer the reviewed path for IAM.
7. Read the stack outputs `DeploymentRoleArn` and `ExecutionRoleArn` (stack
   `<ns>-<env>-bootstrap`; CloudFormation console > Outputs, or
   `aws cloudformation describe-stacks --stack-name <ns>-dev-bootstrap --query "Stacks[0].Outputs"`).

### Where each variable comes from

| Variable | Where it is set | Value | How to obtain |
| --- | --- | --- | --- |
| Account variable (for example `DEV_ACCOUNT`) | Operator shell and CI deployment variable | 12-digit account ID | AWS console account menu, or `aws sts get-caller-identity --query Account --output text` |
| `BOOTSTRAP_OIDC_AUDIENCE` | Operator shell only | Audience of the CI provider | CI provider OIDC settings |
| `BOOTSTRAP_OIDC_SUBJECT` | Operator shell only | Repository and deployment environment, never a branch | CI provider OIDC settings |
| `BOOTSTRAP_OIDC_PROVIDER_ARN` | Operator shell only | ARN of the IAM OIDC provider | Output of `bootstrap.sh provider`, or `aws iam list-open-id-connect-providers` |
| Deployment-role variable (for example `DEV_DEPLOYMENT_ROLE`) | CI deployment variable | DeploymentRoleArn | Bootstrap stack output |
| Execution-role variable (for example `DEV_EXECUTION_ROLE`) | CI deployment variable | ExecutionRoleArn | Bootstrap stack output |
| `AWS_REGION` | CI deployment variable | The region of the row in `environments.conf` | The configuration file |

Operator variables are exported only in the shell session and never written to Git. The scripts
never print them.

### Verification

- `bash scripts/bootstrap.sh status dev` shows `OK` for the provider, the three
  `BOOTSTRAP_OIDC_*` variables, the bootstrap stack and its termination protection.
- Run the pipeline `test-<env>-oidc`: it authenticates and checks the account and role identity
  (`sts get-caller-identity`) only. It does **not** prove that the permissions are least privilege.
- Optional, needs AWS credentials: validate the policies with IAM Access Analyzer
  (`aws accessanalyzer validate-policy`; policy validation is free, see
  [policy validation](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-policy-validation.html)).
- Offline tests cannot attest deployed trust, permissions, boundaries or account security.

Never broaden permissions to fix an AccessDenied. Find which action and resource were denied,
and extend the template with that exact action on that exact resource through `plan` and
`apply` (see the IAM standard in `docs/agent/standards/iam.md`).

## Security model

- Anyone who can run a pipeline step with `deployment: <env>` receives that environment's
  OIDC token and can assume that environment's DeploymentRole. Configure Bitbucket **deployment
  permissions** (a Premium feature) and **branch restrictions** so that only the intended
  branches and people can run deployment steps. Verify these settings in the Bitbucket UI; they
  live outside the repository.
- The pipeline YAML, Guard rules and checks live in the repository, so someone who can merge
  unreviewed changes, or run a deployment step from an unprotected branch, can change or skip
  them. On the AWS side the role permissions, the trust conditions and the WorkloadBoundary
  limit the damage, but the ExecutionRole can still change bucket policies and public-access
  settings and create bounded roles with any trust: Guard is what keeps those changes safe.
  Therefore: protect deployment environments (above), enable **account-level S3 Block Public
  Access** (checked by `bash scripts/bootstrap.sh status <env>`), and prefer an SCP/RCP baseline
  that denies public buckets and trust outside the organization.
- The trust policy pins one repository and one deployment environment. Branch names grant nothing.
- Use separate AWS accounts per environment, especially for production, when possible.
- Consider service control policies (SCP) and resource control policies (RCP) at the organization
  level, and an IAM Access Analyzer external-access analyzer to detect unintended public or
  cross-account access. See [IAM best practices](https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html).
- The pipeline receipt (`.validation/deploy-receipt.sha256`) proves that the validated bytes are
  deployed; it is not a signature, and a hand-written receipt is a deliberate bypass.

## Official documentation

- [IAM OIDC providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
- [Roles for OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html)
- [Permissions boundaries](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html)
- [CloudFormation service role](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-iam-servicerole.html)
- [Termination protection](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-protect-stacks.html)
