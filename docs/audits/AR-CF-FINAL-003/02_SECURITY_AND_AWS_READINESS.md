# AR-CF-FINAL-003 — 02 · Security and AWS readiness

Offline verification is distinguished from real-AWS behaviour throughout. No AWS call was made.
Official sources were retrieved on 2026-11-18.

## 1. CloudFormation condition keys (Service Authorization Reference)

Source: the machine-readable reference
`https://servicereference.us-east-1.amazonaws.com/v1/cloudformation/cloudformation.json` (v1.5).

| Action | Keys supported | Used by the profile | Effect when the key is absent |
| --- | --- | --- | --- |
| `CreateChangeSet` | `ChangeSetName`, `RoleArn`, `ResourceTypes`, `TemplateUrl`, `StackPolicyUrl`, tags… | `StringEquals RoleArn` = execution role; `StringLike ChangeSetName` = `review-*` | Calling without `--role-arn` gives an absent key, so `StringEquals` is false and the call is denied |
| `ExecuteChangeSet` | **`ChangeSetName` only** | `StringLike ChangeSetName` = `review-*` or the change-set ARN form | n/a (the name is a required parameter) |
| `DeleteChangeSet` | `ChangeSetName` only | same as Execute | n/a |
| `DescribeChangeSet` | `ChangeSetName` | not restricted (read) | — |
| `CreateStack` / `UpdateStack` / `DeleteStack` / `RollbackStack` / `ContinueUpdateRollback` | `RoleArn` (+ others) | **not granted** to the deployment role | — |
| `GetTemplate`, `DescribeStacks`, `CancelUpdateStack`, `UpdateTerminationProtection`, `SignalResource` | none | read actions granted; the others not granted | — |

Conclusions:

1. `RoleArn` cannot constrain `ExecuteChangeSet`. The binding between a change set and the execution role is established at creation, which the deployment role can only perform with `RoleArn` equal to the execution role. Execution is limited to `review-*` names. **Residual (documented, unchanged):** a `review-*` change set created by *another* principal with another role on a project stack could be executed by the deployment role. Mitigations:
   - operators must not create `review-*` change sets;
   - `deploy.sh execute` checks the stack's current `RoleARN` and the template binding;
   - CloudTrail.
2. The deployment role holds no direct stack mutation (`CreateStack`, `UpdateStack`, `DeleteStack`, rollback actions). Every change goes through a change set, so no `RoleArn`-free path exists.
3. `aws:ResourceAccount` (IAM User Guide, global keys) is present for most actions, and S3 is not in the unsupported list. `s3:CreateBucket` is kept in a separate statement without the key: the bucket does not exist yet, and global bucket names make a foreign-account target fail anyway.

## 2. R2-F8: `bootstrap.guard` hardening

Method: 19 mutations of the shipped bootstrap template were run through `bootstrap.guard` and `security.guard` (cfn-guard 3.2.1). The harness was run before and after the change; its results are below.

| Mutation | Before | After |
| --- | --- | --- |
| `NotAction`/`NotResource` in deployment/execution allows; `Fn::If` around Policies, Statement or Action | caught | caught |
| Literal `*` subject, missing `sub`/`aud`, `sts:AssumeRole` in trust, `Federated: *` | caught (`iam_role_trust_restricted`) | caught |
| `cloudformation:RoleArn` as literal ARN / via `StringLike *` | **passed** | BST-03 |
| CreateChangeSet without `ChangeSetName` | **passed** | BST-08 |
| Execute/DeleteChangeSet without `ChangeSetName` | **passed** | BST-08 |
| Boundary on `Resource: '*'` | **passed** | BST-07 |
| S3 boundary statement without `aws:ResourceAccount` | **passed** | BST-07 |
| `Transform` (macro) in the bootstrap template | **passed** | BST-09 (new rule `bootstrap_no_transform`) |
| Execution role without the Deny protecting `ci/`, `cloudformation/` and the boundary | **passed** | BST-06 (defence in depth) |

The independent review (§8) then found three more bypasses, all fixed and covered by fixtures:
- the boundary attached to identities via `Roles`, `Users` or `Groups`;
- unanchored boundary ARNs (`*${Namespace}-…`, any region or account, non-S3 services);
- required Deny statements neutralised by a `Condition`.

In total, eleven bootstrap fixtures were added in this round and six are in `REQUIRED`. The shipped template still passes. Final `fixture_check.py`: 7 positive and 67 negative fixtures, 26 rules, all passing.

Limits: Guard cannot prove that the `Fn::GetAtt` in `RoleArn` names the *execution* role rather than another bootstrap role. Only two identity classes can exist (BST-01), and PassRole is pinned the same way (BST-02). Dynamic policy documents fail closed (`iam_documents_literal`, regex mismatch on intrinsic functions).

## 3. OIDC

- Trust:
  - `StringEquals aud` = workspace UUID audience;
  - `StringLike sub` = `{repo-uuid}:{env-uuid}:*`;
  - `Federated` = parameter-validated provider ARN for the workspace issuer;
  - action `sts:AssumeRoleWithWebIdentity` only.
  
  Other repositories and other environments cannot match: UUIDs are fixed-length and braced, and only the step segment is a wildcard. Steps without `deployment` have no environment UUID in `sub`.
- Offline evidence:
  - the bootstrap suite (subject/audience format, provider/issuer match);
  - the Guard trust rules;
  - TPL-04/06.
- The claims are documented by Atlassian; no real token was decoded (pending, see §6).

## 4. Credential lifetime (7.5)

Finding: the previous residual ("1 h session vs 90 min step") was incomplete.
- `deploy.sh` exports `AWS_ROLE_ARN` plus `AWS_WEB_IDENTITY_TOKEN_FILE`, so credentials come from `AssumeRoleWithWebIdentity` with the step token.
- The AWS CLI may cache the STS session across processes; this is not verified, and the reviewer recalls a `JSONFileCache`. Every new session needs a valid token.

A step can therefore reach AWS only until the **later of token expiry and the cached session's end**. The Bitbucket token lifetime (`exp`) is not documented numerically in the Atlassian sources found. Raising `max-time` extends neither, and the token cannot be refreshed inside a step.

Implemented (offline-tested in the engine suite):
- `token_remaining` reads `exp` from the JWT payload and prints only a number, never the token. The test asserts that no `eyJ` fragment reaches the log.
- `--auth-only` (`test-<env>-oidc`) logs `token lifetime left: <n> s`. This is the sandbox measurement tool.
- `execute` refuses to call `execute-change-set` when less than 120 s of token remain. This is conservative: with a cached session the call might still succeed. Test: an expired synthetic JWT never reaches `execute-change-set`.
- If polling fails after token expiry, the error says the credentials cannot be renewed and that the operation continues in AWS and must be inspected before any retry. This branch has no offline test (review LOW).
- An `exp` with leading zeros is read in base 10 (review LOW).

Residual: a single stack that runs longer than the remaining token lifetime still loses its poller; the stack itself continues. Mitigation: one stack per step, then inspect.

## 5. GetTemplate binding (7.6)

- `deploy.sh execute` compares `get-template --change-set-name <arn> --template-stage Original --query TemplateBody --output text` with the receipt-verified catalog file (CR removed). This is **textual equality** of the submitted body, not semantic equivalence. Any serialisation difference fails closed.
- JSON-bodied templates come back from the CLI as objects and therefore fail closed (catalog requires YAML, R2-F6).
- `Original` is what was submitted, so transforms do not affect the comparison. The receipt binds the file hash, so a different template cannot pass.
- Offline: the simulator returns the body recorded at `create-change-set`; the forged-template test fails as expected.
- **Pending in AWS:** byte fidelity of `Original` for YAML (line endings, trailing newline, BOM).

## 6. Cross-project isolation (7.7)

Within one project, overlapping `<ns>-<env>-` prefixes are refused (engine and bootstrap). Across projects in one account, the namespace is derived from the project name and may contain hyphens, so prefixes can overlap (for example `app` plus `dev`, versus `app-dev` plus `x`). Forbidding hyphens would break the default derivation and existing projects.

Classification: **organisational control**:
- one namespace registry per account, or one account per workload/environment (AWS multi-account guidance);
- an SCP/RCP baseline.

This is documented in AWS_SETUP.md (R2-F3). No software claim of complete isolation is made.

## 7. Real-AWS validation package (prepared, NOT executed)

| Class | Content | Where |
| --- | --- | --- |
| READ-ONLY | identity, account, region; bootstrap outputs; termination protection; provider audience; trust (`sub`/`aud` pinning, web identity only) | `sandbox/readonly_checks.sh` |
| SIMULATION | `iam simulate-principal-policy` with context keys. CreateChangeSet: allowed only with the execution `RoleArn` and a `review-*` name. ExecuteChangeSet: allowed for `review-*`, implicit deny otherwise, explicit deny on `*-bootstrap`. No DeleteStack, no PassRole of other roles. ExecutionRole: `PutBucketPolicy` allowed only with the same `aws:ResourceAccount`; `CreateRole` without boundary denied; IAM changes to `ci/` roles explicitly denied | `sandbox/readonly_checks.sh` |
| OIDC live | `test-<env>-oidc`: identity plus `token lifetime left`; negative runs from a step without `deployment` and from another environment | Bitbucket UI (procedure: AR-CF-HARDEN-002 `10_FINAL_HANDOFF.md`, phases 3–4) |
| RESOURCE CREATION | provider (`bootstrap.sh provider --authorize-create`), bootstrap plan/apply, first change set | phases 1, 2, 5, 8: each needs explicit authorisation |
| DESTRUCTIVE | bucket emptying, stack deletion, provider deletion | phase 9: explicit, manual |

The simulator evaluates identity policies and boundaries only. SCPs/RCPs, resource policies and the change-set-to-role binding at execution need the live phases. Every item above is **AWS_SANDBOX_PENDING**.

## 8. Independent review (Opus, adversarial, read-only) and resolution

| ID | Sev. | Finding | Resolution |
| --- | --- | --- | --- |
| F3-R1 | HIGH | Workload boundary attachable to identities (`Roles`/`Users`/`Groups`) passes Guard: the CI role would gain data-plane rights directly | **Fixed**: BST-07 requires `Roles`/`Users`/`Groups` absent; fixture `bootstrap-boundary-attached-to-role` |
| F3-R2 | HIGH | BST-07 prefix regex not anchored: `*${Namespace}-…`, any region/account, any service (for example an SQS queue in another account) pass | **Fixed**: anchored ARN, either S3 (account bound by `aws:ResourceAccount`) or `${AWS::Region}:${AWS::AccountId}` then the project prefix; fixture `bootstrap-boundary-unanchored-resource` |
| F3-R3 | MEDIUM | Required Deny statements (BST-04, BST-06) accept a never-true `Condition` | **Fixed**: `Condition !exists` on all three; fixtures `bootstrap-identity-deny-conditioned`, `bootstrap-stack-deny-conditioned` |
| F3-R4 | LOW | `Fn::GetAtt` target in `RoleArn`/PassRole not bound to the execution role | Accepted: not exploitable (CloudFormation cannot assume an OIDC-only role; dual trust fails BST-05); documented |
| F3-R5 | LOW | "Every CLI process re-assumes the role" possibly wrong (CLI session cache) | **Fixed wording** (code comment, ci-cd standard, troubleshooting, §4); real behaviour is AWS_SANDBOX_PENDING |
| F3-R6 | LOW | Octal parsing of `exp` with leading zeros | **Fixed** (`10#`) |
| F3-R7 | LOW | Expiry-during-polling branch untested | Open (follow-up) |
| F3-R8 | LOW | `security` marker documented as kept in FAST but unused; shard printed "FULL" | **Fixed** docstring and shard label |
| F3-R9 | LOW | Repository CI actions pinned by tag | **Fixed**: checkout v4.2.2 and setup-uv v6 pinned by commit SHA (from the GitHub API) |
| F3-R10 | LOW | CI-03 digest check was a substring test | **Fixed**: `@sha256:[0-9a-f]{64}$` |
| F3-R11 | LOW | Boundary cannot hold `Resource: '*'`-only actions | Documented limit in the IAM standard (change needs Guard + ADR) |
| F3-R12 | LOW | Detached/old manifests make all CI files optional | Accepted, documented fallback (ADR 0007) |

After the fixes, the reviewer's 26-mutation harness and the 23-mutation harness of §2 were rerun. Every bypass fails. The only passing variants are those the reviewer classified as more restrictive or harmless, plus F3-R4.
