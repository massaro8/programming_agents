# AR-CF-KT-001 — 07 · Independent review

Two independent reviewers (model family Opus, separate sub-agents, read-only, without the
implementers' reasoning) reviewed the intervention after the first implementation pass:

- **Security reviewer**: tried to bypass the IAM, trust, bootstrap, engine and pipeline
  controls with 52 probe templates and 14 probe pipelines, run against the real
  cfn-guard 3.2.1, cfn-lint 1.57.2 and `template_checks.py`.
- **Independent reviewer**: correctness, architecture, generalization, compatibility,
  documentation, tests, lock-in, regression and matrix honesty; generated extra Hybrid and
  Python projects.

Findings were verified by the lead before fixing (each bypass was reproduced or the probe
re-run). After the fixes, the reviewer's probe corpus was re-run against the new rules.

## Findings and corrections

| ID | Sev. | Finding (short) | Correction | Verification |
| --- | --- | --- | --- | --- |
| S-C1 | CRITICAL | Bootstrap escalation passed: separate `AWS::IAM::Policy` on the deployment role, mixed-case IAM actions, decoy Deny, boundary rewrite via `CreatePolicyVersion`, `Null` boundary condition, IAM users, `cloudformation:*` | `bootstrap.guard` rewritten as an **allow-list**: only roles + boundary (BST-00); per-class action allow-lists; Deny must cover every non-read CFN action on the bootstrap stack; boundary condition must be `StringEquals` = `Ref` boundary; IAM limited to the workload path; `UpdateAssumeRolePolicy` removed from the shipped execution role | Regenerated probes b01–b10 all blocked **by the intended rule**; fixtures `review-bootstrap-*` with clause IDs |
| S-C2 / I-M2 | HIGH | Trust bypass: `Effect`/`Statement`/`Principal` via `Fn::If`, foreign OIDC via `Fn::Join`, Google/Cognito federation, `?*` subject, root + `aws:PrincipalArn: '*'` | Literal-document rule (IAM-00/05), only `AWS`/`Service`/`Federated` keys, federated only this account's OIDC provider (Fn::Sub or pattern-validated `Ref`, TPL-06), `sub` must start with a literal segment, `aws:PrincipalArn` must be a same-account role ARN without wildcard | t01–t14 blocked; fixtures `review-trust-*`, `trust-root-wildcard-principal-arn` |
| S-C3 | HIGH | Policy documents as JSON strings / `Fn::If` / `Policies` item `Fn::If` not evaluated; single-map `Statement` skipped Allow filters | `iam_documents_literal`: documents, entries and statements literal; `Statement` must be a list; Effect exactly Allow/Deny | w01–w04, w10–w12, w14 blocked; fixtures `review-policy-json-string`, `iam-managed-policy-wildcard` |
| S-C4 / I-H1 | HIGH | Case-sensitive action matching; `?` wildcards; escalation on `arn:*:iam::*:*` | All action regexes `(?i)`; `iam_action_syntax` (no `?`, no inner `*`); IAM/STS writes on wildcard account/partition rejected; `CreatePolicyVersion`/`SetDefaultPolicyVersion`/users/keys forbidden everywhere | w05–w09 blocked; fixtures `iam-lowercase-escalation`, `review-action-qmark`, `review-wildcard-account-escalation` |
| S-C5 / I-M1 | HIGH | `pipeline_check` bypasses: parallel validate+deploy, conditional validation, `echo …check`, `|| true`, `cd scripts && ./deploy.sh`, raw `aws cloudformation deploy`, `pipe:`, `import:`, manual `parallel`/`stage` first, `echo $BITBUCKET_BRANCH` as branch check, `bootstrap.sh` in CI | Any `oidc`/`deployment` step is deploying unless only read-only engine modes; AWS CLI writes detected; exact validation command lines only, no `condition`; same-`parallel` validation does not count; `pipe:`/`import:` rejected; CI-01 on parallel/stage; CI-04 needs a real comparison; CI-07 forbids `bootstrap.sh` | All 14 probe pipelines + reviewer `p1.yml` fail with the expected IDs; shipped pipelines pass; 8 new pytest regressions |
| S-C6 | HIGH | Resource policies and other grant paths ungoverned (bucket/KMS/Lambda, SSO permission set, policies on roles by name, transforms, nested stacks, admin-grade managed policies, boundary set to admin) | RES-01/RES-02, WRK-03/05, TPL-05, extended case-insensitive admin managed list, WRK-01 boundary must be the project workload boundary | r01–r11 blocked; fixtures `review-bucket-policy-foreign`, `review-lambda-permission-public`, `review-kms-key-public`, `review-sso-permission-set`, `review-policy-on-foreign-role` |
| S-C7 | MEDIUM | Execution role could rewrite trust (`UpdateAssumeRolePolicy`) | Removed from the shipped role and from the BST-05 allow-list (replace a role to change trust) | Shipped template passes; adding it back fails BST-05 |
| S-C8 / I-L2 | MEDIUM | `apply` trusted the self-asserted description fingerprint | `apply` compares the change set's stored template (`get-template --template-stage Original`) and its parameters with the local ones | Bootstrap tests "matching label but different planned template/parameters" refused (68/68) |
| S-C9 | LOW | Fixtures proved rules, not clauses; deny-only role false positive; no TPL fixtures | Fixtures may declare clause `Ids`; `fixture_check.py` requires each ID among Guard's failed clause messages; top-level `let`+`when` selections (no parameterized rule) removed the deny-only false positive | 52 negative fixtures pass with IDs where declared; TPL checks covered by pytest + stress test |
| I-H2 | HIGH | Hybrid validation step could not run (`uv` missing) | Hybrid pipeline installs pinned `uv` and runs `uv sync --locked --all-groups` before `check` | `tests/test_composition.py` asserts it (and its absence in pure CloudFormation) |
| I-M3 | MEDIUM | Reference doctor ignored README, ARCHITECTURE and `docs/infrastructure/**` (Hybrid standards) | Scope widened; Hybrid infrastructure docs resolve paths against `infrastructure/` too; stale template paths fixed | Fresh projects of all five family/profile shapes pass (no xfail) |
| I-M4 | MEDIUM | Stale "deploy-only" statements, pipeline header pointing to a non-existent ADR, deploy.sh header | Root README/ARCHITECTURE, ADR 0004 status, pipeline header, deploy.sh header updated | reference check + review |
| I-M5 | MEDIUM | Matrix claimed evidence that did not exist yet; over-claimed statuses | Statuses re-evaluated after the fixes; 05/06 written from executed commands only | this folder |
| I-L1 | LOW | Wrong comment about OIDC token injection | Comment corrected | — |
| I-L3 | LOW | Doctor now scans more files: older repos may start failing | Changelog entry marked breaking; noted in 04 and 08 | — |
| I-L4 | LOW | `agentready-bootstrap` fingerprint prefix | Renamed `repository-bootstrap` | — |
| I-L5 | LOW | AgentReady-internal docs name the audited project | Left as is: internal history (pre-existing ADR 0004 and audit docs); templates are clean (identifier scan + grep) | — |
| I-L6 / I-L7 | LOW | `execute-reviewed` branch==environment sample; missing CI-05 | Comment added; CI-05 marked reserved | — |

## Accepted residual items (not fixed)

| Item | Why accepted |
| --- | --- |
| `deploy.sh` has no static gate of its own (deploy image has no Guard) | The validation step precedes every deploying step in the same pipeline run and `pipeline_check` enforces it; an artifact-hash handoff between steps is deferred |
| Execution role may receive extra service actions (probe b11, e.g. `ec2:RunInstances`) | Domain permissions are the documented extension point; passing roles stays limited to bounded workload roles and declared services |
| Guard cannot prove condition semantics (a condition that never matches) | Static analysis limit; IAM Access Analyzer `validate-policy` is deferred (AR-P2-03) |
| Live AWS behaviour of the bootstrap comparisons (`get-template` text form, parameter listing) | Verified only against a fake AWS CLI; requires a sandbox account |

## Final verification after corrections

See `05_REGRESSION_RESULTS.md` (commands and outputs) and `06_GENERATED_PROJECT_VALIDATION.md`.
