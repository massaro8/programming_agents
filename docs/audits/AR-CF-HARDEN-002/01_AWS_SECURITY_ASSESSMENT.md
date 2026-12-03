# AR-CF-HARDEN-002 — 01 · AWS security assessment

Scope: the CloudFormation profile (and its Hybrid composition) as generated from branch
`ar-cf-kt-001-cloudformation-hardening` @ `83197eb`. Method: code reading of the rendered
template, an independent Opus security audit (read-only, adversarial), official documentation
(see 02), offline tests (see 07). Nothing was executed against AWS. `[code]` = verified in
code or offline tests, `[AWS]` = requires a real account to confirm.

## 1. Identity model and privilege matrix

| Identity | Needed when | Trust | Can do | Cannot do | Session / scope |
| --- | --- | --- | --- | --- | --- |
| Operator (human) | Bootstrap and provider setup only | Own SSO/temporary credentials | Create the IAM OIDC provider, plan/apply the bootstrap stack | Nothing in CI; never stored in the repository | Outside the generated templates |
| IAM OIDC provider | Once per account and CI workspace | — | Lets tokens of `api.bitbucket.org/2.0/workspaces/<ws>/pipelines-config/identity/oidc` be exchanged | — | Shared account configuration, never modified automatically |
| DeploymentRole `/<ns>/<env>/ci/` | Every environment deployed from CI | OIDC provider; `aud` = workspace audience (StringEquals); `sub` = `{repo-uuid}:{env-uuid}:*` (StringLike, pattern-enforced) | CreateChangeSet `review-*` on `<ns>-<env>-*` with RoleArn = ExecutionRole; Describe/GetTemplate; Execute/Delete `review-*`; PassRole of the exact ExecutionRole to CloudFormation | IAM writes; UpdateStack/DeleteStack; any non-read action on `*-bootstrap`; change sets with another role | Role default 1 h; one account, one region, one environment |
| ExecutionRole `/<ns>/<env>/cloudformation/` | Every environment | `cloudformation.amazonaws.com` | Configure `<ns>-<env>-*` buckets of this account; create/update/delete roles under `/<ns>/<env>/workload/` only with the boundary; PassRole of workload roles to listed services | Remove the boundary; touch `ci/`, `cloudformation/` roles or the boundary; attach managed policies; rewrite trust (`UpdateAssumeRolePolicy` absent) | Used by every catalog stack of the environment |
| WorkloadBoundary | Whenever catalog stacks create roles | — | Ceiling: S3 objects/listing of project buckets of this account, project log streams | IAM, STS, Organizations | Allow-only (BST-07) |
| Workload roles `/<ns>/<env>/workload/` | Only when a stack needs a runtime identity | Service principals or same-account principals (Guard IAM-05) | Inline least-privilege policy within the boundary | Exceed the boundary; generated names only | Created by catalog stacks |

Self-modification: no identity can change its own or another deployment identity's policies,
trust or boundary `[code]`. Separate environments get separate roles, paths and stack
prefixes; separate accounts per environment are recommended for production but not imposed.

## 2. Findings and resolution

| ID | Severity | Finding | Resolution | Status |
| --- | --- | --- | --- | --- |
| H2-01 | HIGH | `deploy.sh` never ran static validation; a direct run, or a pipeline without the validate step, sent unvalidated templates to AWS | Validation receipt written only by the last stage of `project.py check`; deploy.sh refuses preflight/plan/execute and the aliases without a covering, matching receipt; CI-08 requires the artifact | Fixed `[code]` |
| H2-02 | HIGH | `OidcSubject` pattern `^[^*].*:.+$` accepted `{repo}:*` (Atlassian's example), letting any environment's or a non-deployment step's token assume the role | Template `AllowedPattern` and bootstrap.sh require exactly `{uuid}:{uuid}:*`; audience pattern added; provider ARN must match the template issuer | Fixed `[code]`; token shape `[AWS]` |
| H2-03 | MEDIUM | Executing a reviewed change set did not compare its content with the repository | `get-template --template-stage Original` must equal the validated catalog template; `cloudformation:GetTemplate` granted | Fixed `[code]` |
| H2-04 | MEDIUM | `ExecuteChangeSet` has no `RoleArn` key: the DeploymentRole could execute any available change set on its stacks, including one planned by an operator with another role | Create/Execute/Delete limited to `review-*` change-set names | Fixed; key value with ARNs `[AWS]` |
| H2-05 | MEDIUM | `<ns>-<env>-*` patterns overlap when one environment name extends another (`prod`, `prod-dr`); the bootstrap Deny named only its own stack | Overlapping prefixes refused by deploy.sh and bootstrap.sh; Deny covers `*-bootstrap`; stack id `bootstrap` reserved in the catalog | Fixed `[code]` |
| H2-06 | MEDIUM | S3 ARNs carry no account: the boundary allowed writes to an attacker-owned bucket with a project-like name | `aws:ResourceAccount` = this account on boundary and ExecutionRole configuration statements | Fixed; per-action key support `[AWS]` |
| H2-07 | LOW | Bootstrap apply ignored `WorkloadServicePrincipals` when comparing parameters | Compared against the expected default | Fixed `[code]` |
| H2-08 | LOW | Fixed STS session name hid per-run attribution in CloudTrail | `deploy-<env>-<build-number>` | Fixed `[code]` |
| H2-09 | LOW | Guard gaps: standalone ingress, IMDSv1 launch templates, KMS rotation; `scoped_ingress` failed every group without inline rules (false positive) | NET-01, IMD-01, KMS-01 with fixtures; `scoped_ingress` limited to groups with inline ingress | Fixed `[code]` |
| H2-10 | LOW | Add-only auto-execution also applies to attachment resources (bucket policy on an existing bucket) | Not changed: blocking it breaks the shipped storage stack's first deployment; the template is now bound to validated content and RES-01 governs policy principals | Accepted residual |
| H2-11 | CRITICAL if deployment permissions are not configured | Whoever can push a branch can write a pipeline step with `deployment: <env>` and obtain that environment's role; Guard, cfn-lint and the branch guards live in the editable repository | Not solvable in the repository: Bitbucket deployment permissions (Premium) and branch restrictions are documented as mandatory for protected environments; the AWS role permissions and boundary are the real boundary; separate accounts, SCP/RCP and an Access Analyzer external-access analyzer recommended | Documented residual |
| H2-12 | MEDIUM | Any other principal in the account with `cloudformation:UpdateStack`/`CreateChangeSet` on `<ns>-<env>-*` stacks inherits the ExecutionRole without PassRole (documented AWS behaviour) | Outside the generated templates; AWS_SETUP.md explains it and recommends an SCP or permission-set Deny | Documented residual |
| H2-13 | LOW | ExecutionRole trust has no `aws:SourceAccount`/`SourceArn` | Not changed: CloudFormation service-role confused-deputy keys not verified | `[AWS]` |

## 3. Controls: offline vs AWS

| Control | Offline (tested here) | Needs AWS |
| --- | --- | --- |
| Guard IAM/trust/bootstrap/resource rules | yes (fixtures) | — |
| Receipt and template binding in deploy.sh | yes (engine tests with simulator) | real `get-template` text format for YAML bodies |
| OIDC subject/audience patterns | yes (template patterns, bootstrap tests) | real token claims, STS acceptance and rejection |
| ChangeSetName / RoleArn / ResourceAccount conditions | documentation only | IAM evaluation in a sandbox |
| Access Analyzer `validate-policy`, `check-no-new-access` | no (API calls; the latter are charged) | optional operator step |
| SCP/RCP, external-access analyzer | no | organization configuration |

## 4. Tooling evaluation

| Tool | Value here | Decision |
| --- | --- | --- |
| cfn-lint, Guard | Core static controls, offline, Windows/Linux | Kept (existing) |
| IAM Access Analyzer | Semantic over-grant detection that regexes miss; needs AWS | Documented as optional operator step; external-access analyzer recommended per account |
| shellcheck | Shell logic is security-critical; offline and cheap | Recommended; not added (no pinned Windows binary in the gate yet) |
| checkov / other IaC scanners | Largely duplicate Guard | Not added |
| Secret scanner | Identifier scan already covers account IDs, keys, UUIDs, home paths | Not added |
| CloudFormation Hooks | Account-side enforcement, needs AWS | Out of scope; candidate for multi-account setups |

No guarantee of absolute security is claimed: the controls reduce the likelihood of a
misconfiguration reaching AWS and limit what a compromised pipeline identity can do.
