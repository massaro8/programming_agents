# Troubleshooting deployment and bootstrap

Each entry has the same five parts: symptom (the exact message of the engine where it has
one), possible cause, how to verify, how to fix, expected result. Messages come from
`scripts/deploy.sh`, `scripts/bootstrap.sh` and `scripts/cfn_lib.sh`. Setup is described in
[AWS_SETUP](AWS_SETUP.md); the path is in [START_HERE](../START_HERE.md). Entries about the
Bitbucket UI refer to the OIDC guide generated with `--ci bitbucket` (`OIDC_BITBUCKET.md`).

Rule for every AccessDenied: **never broaden permissions to make it pass.** Identify the denied
action and resource, then change the bootstrap template through `plan` and `apply`.

Quick map: errors starting with `OIDC authentication failed` are almost always a mismatch
between the token and the trust policy (issuer, audience, subject, repository UUID, environment
UUID). Show the trust of the role in the console (IAM > Roles > DeploymentRole > Trust
relationships) and compare it with the token values in Bitbucket.

## Authentication and trust

### Wrong issuer
- **Symptom:** `OIDC authentication failed` (AWS: `InvalidIdentityToken`, or the provider is not found).
- **Possible cause:** The IAM provider URL or the condition-key prefix in the template uses another workspace slug than the token issuer; `REPLACE_WITH_WORKSPACE` left unchanged or misspelled. Bootstrap: `OIDC provider ARN does not match the workspace issuer in the bootstrap template`.
- **How to verify:** `aws iam list-open-id-connect-providers`; compare with the Identity provider URL on the Bitbucket OpenID Connect page. In the repository: `grep -n "pipelines-config" stacks/bootstrap/deployment-identities.yaml`.
- **How to fix:** Correct the slug in the template and the provider URL; re-run `bootstrap.sh plan` and `apply`. An IAM provider URL cannot be edited: create the right one.
- **Expected result:** `bash scripts/bootstrap.sh status <env>` shows `OK` for the provider; the pipeline `test-<env>-oidc` succeeds.

### Wrong audience
- **Symptom:** `OIDC authentication failed` (AWS: not authorized to perform `sts:AssumeRoleWithWebIdentity`, or an audience error). Bootstrap: `OIDC audience must be ari:cloud:bitbucket::workspace/<workspace-uuid>`, `Set BOOTSTRAP_OIDC_AUDIENCE to the Audience shown in Repository settings > Pipelines > OpenID Connect`, `The provider exists without this audience; ...`.
- **Possible cause:** `BOOTSTRAP_OIDC_AUDIENCE` differs from the Audience shown in Bitbucket, or the IAM provider was created without it as client ID.
- **How to verify:** `aws iam get-open-id-connect-provider --open-id-connect-provider-arn <arn> --query ClientIDList`; compare with the Bitbucket Audience.
- **How to fix:** Export the exact audience and re-plan. If an existing provider lacks it, add it deliberately after review with `aws iam add-client-id-to-open-id-connect-provider` (it is shared account configuration).
- **Expected result:** The client ID list contains the audience; authentication succeeds.

### Wrong subject, wrong repository UUID, wrong environment UUID
- **Symptom:** `OIDC authentication failed`, with an AWS message that the identity is not authorized to assume the role. Bootstrap: `OIDC subject must be {repository-uuid}:{deployment-environment-uuid}:* (one repository, one deployment environment)`.
- **Possible cause:** `BOOTSTRAP_OIDC_SUBJECT` has the wrong repository UUID (a fork, another repository), the UUID of another deployment environment, lost braces, or a branch name instead of UUIDs. A step that does not declare `deployment: <env>` has no environment part in `sub`.
- **How to verify:** In Bitbucket, open the OpenID Connect page, pick the environment in its dropdown and compare the `sub` of the example token with the trust condition of the role (IAM > Roles > Trust relationships). Check that the pipeline step has `deployment: <env>` and that the environment is the one from `deployment/environments.conf`.
- **How to fix:** Export the correct subject (braces included, `:*` last) and run `bootstrap.sh plan` and `apply` to update the role trust, and review the IAM change in the change set.
- **Expected result:** `test-<env>-oidc` logs `OIDC identity verified; token lifetime left: <n> s; nothing deployed`.

### Wrong role ARN or account
- **Symptom:** `Missing/invalid DeploymentRole ARN`; `Separate same-account ExecutionRole required`; `Missing expected account reference`; `Unexpected assumed account/role identity`; `Unexpected stack ExecutionRole; use the separately authorized role migration procedure`.
- **Possible cause:** A variable holds a role name instead of the full ARN, an ARN of another account or environment, both variables are the same, or the account variable is not a 12-digit number.
- **How to verify:** Compare the variables with the bootstrap outputs `DeploymentRoleArn` and `ExecutionRoleArn` of the same environment, and the account variable with the account of the ARN.
- **How to fix:** Correct the Bitbucket deployment variables of that environment. For `Unexpected stack ExecutionRole` an operator must investigate: an existing stack has another service role; no automatic migration exists.
- **Expected result:** `test-<env>-oidc` passes; the plan step creates its change set.

### Token not available, or step without OIDC
- **Symptom:** `Missing Bitbucket OIDC token; configure oidc: true and deployment`; `Deployment disabled by default: explicit deployment environment required`.
- **Possible cause:** The step lacks `oidc: true` or `deployment: <env>`, the script runs outside Bitbucket, or the validation step (which unsets the token on purpose) runs a deploy command.
- **How to verify:** Open `bitbucket-pipelines.yml` and check that the failing step has both keys (`python scripts/pipeline_check.py` lints the file).
- **How to fix:** Add `oidc: true` and `deployment: <env>` to the deploying step; do not run `deploy.sh` locally against AWS with copied tokens.
- **Expected result:** The step reaches `OIDC identity verified`.

### OIDC token expired
- **Symptom:** `OIDC token expires in <n>s; rerun the step before executing`, or `AWS call failed after the OIDC token expired while <stack> was executing`.
- **Possible cause:** Credentials come from `AssumeRoleWithWebIdentity` with the step token. A cached STS session can outlive the token, but renewing it needs a valid token, so long waits for a stack can outlive the credentials.
- **How to verify:** Run `test-<env>-oidc`: it logs `token lifetime left: <n> s` (only the number, never the token). Then inspect the stack with the `inspect-<env>` pipeline or the console.
- **How to fix:** If the stack is still in progress, wait and inspect; never re-execute blindly. Rerun the step (a new token is issued) only after the remote state is known. Split long catalogs so that one step executes one stack.
- **Expected result:** The rerun reaches `OIDC identity verified` and the next change set executes with a fresh token.

### Incorrect environment between pipeline and trust
- **Symptom:** `Branch/deployment environment mismatch`; `Region mismatch or missing AWS_REGION`; `Deployment workflow is unconfigured for this environment`; `Inherited credential source forbidden: <name>`.
- **Possible cause:** The pipeline runs a branch or deployment environment different from the row in `deployment/environments.conf`, or the trust of the role was created for another environment UUID than the step uses. `AWS_REGION` is missing or differs from the row. A static AWS variable is set in the repository.
- **How to verify:** Compare branch, `deployment:` name, the environments.conf row and the `sub` UUID pair in the role trust.
- **How to fix:** Align the three (branch, deployment environment, row) and recreate the trust with the right UUIDs if needed. Remove static AWS credential variables.
- **Expected result:** `test-<env>-oidc` passes from the mapped branch only.

## Permissions

### AccessDenied
- **Symptom:** `Cannot inspect stack <name> (access/network error; not treated as absence)`; `Cannot inspect change set`; `Cannot list IAM OIDC providers (iam:ListOpenIDConnectProviders)`; `Provider creation failed (iam:CreateOpenIDConnectProvider)`.
- **Possible cause:** The role or the operator lacks the one action named; the stack name is outside `<ns>-<env>-*`; the stack is the bootstrap stack (explicitly denied to the DeploymentRole).
- **How to verify:** Read the denied action and resource in the AWS error text or CloudTrail. Check the role policy in the template.
- **How to fix:** Extend the template with that exact action on that exact resource, through `bootstrap.sh plan` and `apply`. Never use wildcards or administrator policies.
- **Expected result:** The same command succeeds; Guard accepts the template.

### PassRole denied
- **Symptom:** `Change-set creation failed` with an error that the DeploymentRole is not authorized to perform `iam:PassRole`.
- **Possible cause:** `DEV_EXECUTION_ROLE` is not the ExecutionRole of this environment (the DeploymentRole may pass only that exact role, only to CloudFormation).
- **How to verify:** Compare the variable with the bootstrap output `ExecutionRoleArn`.
- **How to fix:** Set the correct ARN. Do not add other roles to the PassRole statement.
- **Expected result:** The change set is created.

### Invalid policy
- **Symptom:** `Static preflight failed: nothing was sent to AWS`; a Guard rule ID (BST-xx, IAM-xx, WRK-xx) in the output; or AWS `MalformedPolicyDocument` at execution.
- **Possible cause:** The template violates the IAM standard (wildcard action, missing boundary, unpinned `sub`) or a policy has an invalid element.
- **How to verify:** `bash scripts/bootstrap.sh check` and `python scripts/project.py check` print the rule and clause. Optional with credentials: `aws accessanalyzer validate-policy`.
- **How to fix:** Edit the template to satisfy the rule (see `docs/agent/standards/iam.md`); never suppress a rule.
- **Expected result:** `bootstrap.sh check` passes with no AWS call.

### Insufficient CloudFormation permissions
- **Symptom:** `Change-set creation failed`; `Cannot inspect change-set status`; `Change set failed ...`; `Change-set template differs from the validated catalog template; plan again`.
- **Possible cause:** The ExecutionRole lacks an action of the resources in the stack (a new resource type, for example), the change set was not created with the ExecutionRole or not named `review-*`, or the stack template differs from the validated one.
- **How to verify:** CloudFormation console > the stack > Events and the change set status reason; CloudTrail for the denied action of the ExecutionRole.
- **How to fix:** Add the minimal action for the project resources to the ExecutionRole in the bootstrap template (plan, review, apply). Re-run validation and plan again.
- **Expected result:** A change set reaches `CREATE_COMPLETE` and is reviewable.

## Provider and bootstrap

### Provider already exists
- **Symptom:** `OIDC provider already exists for this workspace and audience; reused, nothing created.`; or `Provider created concurrently by someone else; run status and reuse it`; or AWS `EntityAlreadyExists`.
- **Possible cause:** An IAM OIDC provider exists for the URL (one per URL per account). This is normal for the second environment of an account.
- **How to verify:** `bash scripts/bootstrap.sh status <env>`.
- **How to fix:** Reuse it: export `BOOTSTRAP_OIDC_PROVIDER_ARN` with the printed ARN. Never delete a provider used by other roles.
- **Expected result:** `status` shows `OK` for the provider.

### Incomplete bootstrap
- **Symptom:** `status` shows `MANUAL`, `CREATE` or `BLOCKED` lines; `Missing BOOTSTRAP_OIDC_AUDIENCE` (or `_SUBJECT`, `_PROVIDER_ARN`); `Replace REPLACE_WITH_WORKSPACE in <template> before planning`; `Expected account variable is unset or invalid: export <VAR>=<12-digit account ID>`; `Operator credentials belong to an unexpected account`; `Operator authentication failed (run aws login or configure a profile)`; `Bootstrap stack unhealthy: <status>`; `Environment <env> is not configured in deployment/environments.conf`.
- **Possible cause:** A required value or step was skipped, the operator is logged in to another account, or the stack ended in a failed state.
- **How to verify:** `bash scripts/bootstrap.sh status <env>` lists what is open and changes nothing. For `BLOCKED`, read the stack events in the console.
- **How to fix:** Do the listed item. For a failed stack, inspect the events before any change; remove and retry only after understanding the cause (termination protection protects a healthy stack).
- **Expected result:** `status` ends with zero open items except `VERIFY`, which is the `test-<env>-oidc` pipeline.

## Validation and configuration

### Missing or stale validation receipt
- **Symptom:** `Missing validation receipt: run python scripts/project.py check first (in CI the validation step passes it as an artifact); nothing was sent to AWS`; `Validation receipt does not cover <path>; validate again`; `Deployment inputs changed after validation (receipt mismatch); validate again; nothing was sent to AWS`; `Malformed validation receipt`.
- **Possible cause:** `check` was not run or failed; the pipeline validation step does not pass `.validation/**` as an artifact; the catalog, `environments.conf` or a stack template changed after validation.
- **How to verify:** `ls .validation/deploy-receipt.sha256`; in Bitbucket the Validate step must declare `artifacts: [.validation/**]`.
- **How to fix:** Run `python scripts/project.py check` (locally) or re-run the pipeline from the validation step. Do not write the receipt by hand: that bypasses validation.
- **Expected result:** `check` prints `Validation receipt written` and the deploy step continues.

### Overlapping environment prefixes
- **Symptom:** `Environments with overlapping stack prefixes: <a> and <b> (rename one)`.
- **Possible cause:** Two environments in one namespace where one name extends the other (for example `prod` and `prod-dr`); IAM and stack patterns `<namespace>-<env>-*` would cover both.
- **How to verify:** Read the rows of `deployment/environments.conf`.
- **How to fix:** Rename one environment or use another namespace for one of them; recreate its identities.
- **Expected result:** The command proceeds past configuration checks.

## First deployment left a stack in REVIEW_IN_PROGRESS

- **SYMPTOM**: `Target stack unhealthy: REVIEW_IN_PROGRESS` on the next run.
- **POSSIBLE CAUSE**: the first (CREATE) change set failed or was never executed; CloudFormation
  keeps an empty stack in `REVIEW_IN_PROGRESS`, and the DeploymentRole cannot delete stacks.
- **HOW TO VERIFY**: CloudFormation console > the stack > Change sets and Events.
- **HOW TO FIX**: an operator deletes the empty stack (it has no resources) after checking it is
  the expected `<namespace>-<env>-<stack-id>`; then fix the cause and run the pipeline again. Do
  not grant `DeleteStack` to the DeploymentRole.
- **EXPECTED RESULT**: the next run plans a fresh CREATE change set.

## IAM, KMS or Lambda permission additions are not executed automatically

- **SYMPTOM**: `AWS::IAM::Role requires explicit change-set review; execute the reviewed ARN separately`.
- **POSSIBLE CAUSE**: intended: automatic runs never execute identity, key or invocation-permission
  additions.
- **HOW TO VERIFY**: the plan output lists the resource and the change-set ARN.
- **HOW TO FIX**: review the change set, then run `execute-reviewed-<env>` with that exact ARN.
- **EXPECTED RESULT**: the reviewed change set executes; nothing else is changed.
