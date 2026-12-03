# IAM standard

Scope: every `AWS::IAM::*` resource in `stacks/`, and the deployment identities in
`stacks/bootstrap/`. Project ADRs and `AGENTS.md` take precedence when they record a
reviewed exception.

## Identity model

| Identity | Where | Trust | May do |
| --- | --- | --- | --- |
| Deployment (CI) role | `stacks/bootstrap/`, path `/<namespace>/<env>/ci/` | OIDC provider; `aud` exact, `sub` pinned to repository + deployment environment | Create/execute change sets on `<namespace>-<env>-*` stacks **with the execution role only**; pass that exact role to CloudFormation; nothing on the bootstrap stack |
| Execution role | `stacks/bootstrap/`, path `/<namespace>/<env>/cloudformation/` | `cloudformation.amazonaws.com` | Domain permissions on project resources; create workload roles **only** with the workload boundary; cannot remove the boundary or touch `ci/`/`cloudformation/` roles |
| Workload boundary | `stacks/bootstrap/` managed policy | — | Allow-only upper bound of every workload role; no IAM, STS, Organizations or account actions |
| Workload roles | catalog stacks, path `/<namespace>/<env>/workload/` | AWS service principals, or same-account principals with conditions | Least-privilege inline policies, capped by the boundary |
| Operator | outside the repository | human, own temporary credentials | Runs `scripts/bootstrap.sh` (`check`, `status`, `provider`, `plan`, `apply`); the only identity that changes the deployment identities; no static keys in the repository |

The DeploymentRole trust is `aud` StringEquals the workspace audience and `sub` StringLike
`{repository-uuid}:{deployment-environment-uuid}:*`. Only the DeploymentRole may operate on
`<namespace>-<env>-*` stacks: a stack service role can be used by anyone allowed to operate on the stack
without `iam:PassRole`. The bootstrap stack has no service role, has termination protection and is never
run by CI. Never broaden permissions to fix an AccessDenied. Setup and role matrix:
[AWS setup](../../infrastructure/AWS_SETUP.md).

Five identities (adding a CI-run bootstrap role and an external-repository pair) are
justified only when the bootstrap itself runs in CI; record that decision in an ADR.

## Mandatory rules (enforced)

| Rule | Check |
| --- | --- |
| Policy documents, `Policies` entries and trust policies are literal mappings; `Statement` is a literal **list**; `Effect` is exactly `Allow`/`Deny`; actions are literal `service:Name`, `service:Prefix*` or `service:*` (no `?`, no inner `*`, no intrinsic functions, no JSON strings) | Guard `iam_documents_literal`, `iam_action_syntax` (IAM-00) |
| No `Action: '*'`, no `NotAction`/`NotResource` in Allow, no wildcard IAM actions, never `iam:CreatePolicyVersion`/`SetDefaultPolicyVersion`/access keys/users/login profiles or Organizations/account actions; no `<service>:*`, privilege-changing IAM or `sts:AssumeRole` on `Resource: '*'` or on a wildcard account/partition | Guard `iam_inline_policies_least_privilege`, `iam_policy_documents_least_privilege` (IAM-01) |
| `iam:PassRole` names a resource and has `iam:PassedToService` | same rules (IAM-02) |
| No administrator-grade AWS managed policies (`AdministratorAccess`, `IAMFullAccess`, `PowerUserAccess`, `SystemAdministrator`, `AWSCloudFormationFullAccess`, `AWSOrganizationsFullAccess`), literal or `Fn::Sub`, any case | Guard `iam_no_admin_managed_policies` (IAM-03) |
| `ManagedPolicyArns` never `Ref` a template parameter | `template_checks.py` TPL-03 |
| No IAM access keys | Guard `iam_no_access_keys` (IAM-04) |
| Trust: only `AWS`, `Service`, `Federated` principals; no `*`, `NotPrincipal`; AWS principals only in this account (`Fn::Sub` with `${AWS::AccountId}` or `Ref AWS::AccountId`); account root only with an `aws:PrincipalArn` naming same-account roles (no wildcard); service principals literal `*.amazonaws.com` | Guard `iam_role_trust_restricted` (IAM-05) |
| Federated trust only to this account's OIDC provider (`Fn::Sub` or a `Ref` to a pattern-validated parameter); `sts:AssumeRoleWithWebIdentity`; `aud` with StringEquals; `sub` starting with a literal repository segment | Guard IAM-06, `template_checks.py` TPL-04, TPL-06 |
| Resource policies (S3, SQS, SNS, KMS key policies) allow only same-account or service principals; `Principal: '*'` only in Deny; Lambda permissions only for AWS services with `SourceAccount`/`SourceArn` | Guard `resource_policy_principals` (RES-01), `lambda_permission_scoped` (RES-02) |
| No `Transform`, `Fn::Transform`, nested stacks or `AWS::Serverless::*` (not statically checkable) | `template_checks.py` TPL-05 |
| Catalog-stack roles: workload boundary (`…-workload-boundary`), `/workload/` path, generated name; no IAM/STS/Organizations/SSO actions except `iam:PassRole`; standalone policies and instance profiles attach only by `Ref` to roles of the same template; no users, groups, managed policies, identity providers or SSO resources | Guard `workload_role_boundary`, `workload_no_identity_administration`, `workload_attachments_local`, `workload_no_identity_infrastructure` (WRK-01…05) |
| Bootstrap contains only roles and the boundary managed policy | Guard `bootstrap_resource_types` (BST-00) |
| Bootstrap roles are only OIDC deployment roles or CloudFormation execution roles, with inline policies | Guard `bootstrap_identity_classes` (BST-01) |
| Deployment role: allow-list of change-set actions and `iam:PassRole` of the exact execution role (`Fn::GetAtt`, to CloudFormation only); change sets require `StringEquals cloudformation:RoleArn` = `Fn::GetAtt` of the execution role (no literal or pattern); create/execute/delete change set limited by `cloudformation:ChangeSetName` = `review-*` (the only key `ExecuteChangeSet`/`DeleteChangeSet` support); no action on every stack; a Deny of every non-read CloudFormation action on the bootstrap stack | Guard `bootstrap_deployment_role_scope` (BST-02…04, BST-08) |
| Execution role: explicit actions only; IAM limited to an allow-list on the workload role path (no `UpdateAssumeRolePolicy`: replace a role to change its trust); role creation requires `StringEquals iam:PermissionsBoundary` = `Ref` of the boundary; Deny `iam:DeleteRolePermissionsBoundary` on the workload path; Deny `iam:*` on the `ci/` and `cloudformation/` paths and the boundary (defence in depth) | Guard `bootstrap_execution_role_boundary` (BST-05, BST-06) |
| Boundary: Allow-only, explicit actions (no `NotAction`/`NotResource`), no IAM/STS/Organizations/account/SSO actions, resources carry the `${Namespace}-${EnvironmentName}` prefix, S3 statements limited by `aws:ResourceAccount` | Guard `bootstrap_boundary_allow_only` (BST-07) |
| Bootstrap templates declare no `Transform` (macros would rewrite reviewed policies) | Guard `bootstrap_no_transform` (BST-09) |

BST-07 limit: the boundary accepts only this account's ARNs that start with the project prefix (S3: account-less ARNs bound by `aws:ResourceAccount`), never attached to an identity, and with no conditions on the required Deny statements. Actions that support only `Resource: '*'` (for example `cloudwatch:PutMetricData`, `ec2:Describe*`, Session Manager's `ssmmessages:*`) therefore cannot be in the boundary: adding them is a reviewed change to `policies/bootstrap.guard` and the template, recorded in an ADR.

All rules select resources **by type and trust**, never by logical ID, Sid or name:
renaming a resource cannot disable a check. Action names are compared
case-insensitively, as IAM does. Anything that cannot be evaluated statically fails. A
permissions boundary limits what a role can do, never who can assume it, so trust is
checked on every role, boundary or not. Every rule has negative fixtures that declare the
rule and the clause ID they must trigger (`tests/fixtures/`).

## Recommendations

- Prefer a service principal with `aws:SourceAccount`/`aws:SourceArn` where the service
  supports it (verify per service in the official documentation before requiring it).
- Write service principals as AWS documents them (`ec2.amazonaws.com`).
- Keep inline policies small; split by domain (`storage-domain`, `workload-roles`).

## Exceptions

Guard 3 ignores `Metadata.guard.SuppressedRules`, so there is no silent suppression. A
legitimate exception (for example cross-account trust for a named partner role) requires
an ADR and a narrowly scoped rule change in `policies/` with a negative fixture proving
everything else is still rejected. Never relax a rule by naming a logical ID.

## Anti-patterns

- Granting the CI role IAM permissions "temporarily".
- Relying on a permissions boundary to protect against cross-account trust.
- Literal account IDs or `arn:aws:` in templates (`template_checks.py` TPL-02).
- Changing deployment identities through the catalog: `stacks/bootstrap/` rows are
  rejected by the catalog loader; use `scripts/bootstrap.sh`.
