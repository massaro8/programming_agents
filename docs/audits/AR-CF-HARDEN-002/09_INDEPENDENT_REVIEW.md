# AR-CF-HARDEN-002 — 09 · Independent reviews

Three separate Opus agents, none given the implementer's conclusions: (1) a deep security audit
of the starting point, (2) an adversarial security review of the changed working tree, (3) a
final general review of diff, tests and evidence. All read-only; no AWS calls.

## 1. Deep security audit of the baseline (before changes)

Findings and their resolution are tracked as H2-01…H2-13 in `01_AWS_SECURITY_ASSESSMENT.md`
(validation not enforced by the engine, repository-wide OIDC subject, unbound reviewed change
sets, `ExecuteChangeSet` without RoleArn key, prefix overlap, S3 ARNs without account, Guard
gaps, organisational residuals).

## 2. Adversarial security review of the changed tree

| ID | Sev. | Finding | Resolution |
| --- | --- | --- | --- |
| R2-F1 | HIGH | A catalog stack could create a bounded role with federated trust (parameter-supplied Cognito/other IdP with permissive `aud`/`sub` patterns, or the account's Bitbucket provider with `{repo}:*`) and pass every static check — a persistent backdoor with the boundary's rights | New Guard rule **WRK-06** (`workload_no_federated_trust`): catalog roles never trust federated identities nor allow web-identity/SAML assumption; fixture `workload-federated-trust`. **TPL-06** now requires an anchored `^arn:` provider-ARN pattern without alternation; **TPL-04** requires an anchored subject pattern without `.*`, `.+`, `|` |
| R2-F2 | MEDIUM | START_HERE claimed that policy/permission additions are not auto-executed, but the engine executed every Add; `CFN_REVIEWED_IAM` as a persistent variable would allow unreviewed IAM additions | Engine: in add-only mode, `AWS::IAM::*`, `AWS::KMS::*`, `AWS::Lambda::Permission` additions always stop for `execute-reviewed-<env>`; engine tests added; docs corrected (bucket policies of new buckets still auto-execute, see residual H2-10) |
| R2-F3 | MEDIUM | Namespace/environment prefixes can overlap across **projects** in one account (`app`+`dev` vs `app-dev`+`x`) | Documented requirement: unique, hyphen-free namespace per shared account (AWS_SETUP.md). Not enforceable from one repository |
| R2-F4 | MEDIUM | Docs called the AWS side "the real boundary" although the ExecutionRole can change public-access settings and create roles with any trust | Wording corrected; account-level S3 Block Public Access is a prerequisite reported by `bootstrap.sh status`; SCP/RCP baseline recommended |
| R2-F5 | LOW | First deployment: `RoleARN` of a `REVIEW_IN_PROGRESS` stack, and a failed CREATE leaving such a stack | Troubleshooting entry added; RoleARN behaviour in sandbox plan `[AWS]` |
| R2-F6 | LOW | JSON content in a `.yaml` template makes execute's text comparison fail closed | Accepted (fail-closed); catalog requires YAML |
| R2-F7 | LOW | `execute` does not compare change-set Parameters (upstream outputs may have changed) | Accepted residual; parameters come only from upstream outputs and `EnvironmentName` |
| R2-F8 | LOW | `bootstrap.guard` less strict than the shipped template (RoleArn value form, ChangeSetName not required, boundary Resource, literal `sub`) | Accepted: the bootstrap is operator-reviewed (plan → review → apply); listed for a follow-up rule hardening |
| R2-F9 | LOW | `aws:PrincipalArn` wildcard check inspects only the first character after `role/` | Accepted residual |
| R2-F10 | LOW | Deploy image tag-pinned (not digest); cfn-lint without hashes; GitHub workflow actions by tag, no `permissions:` | Accepted residual; documented |
| R2-F11 | LOW | `bootstrap.sh` could exit silently if the issuer key is missing | Fixed (`|| true`, then explicit messages) |

Reviewer's "checked and sound" list included: receipt parsing, path and symlink safety,
coverage and Hybrid prefix; every deploying pipeline variant validates first and publishes the
receipt (CI-08); DeploymentRole conditions; OIDC patterns; ExecutionRole limits; init option
injection resistance; optionality of `--ci none|github`; docs commands exist.

## 3. Final independent review (diff, tests, evidence)

The reviewer generated six projects (CloudFormation default, Bitbucket with environments,
GitHub, none; Hybrid GitHub and Hybrid Bitbucket): doctor healthy, pipeline and reference
checks pass, receipt gate reproduced.

| ID | Sev. | Finding | Resolution |
| --- | --- | --- | --- |
| R3-F1 | MEDIUM | `bootstrap.sh status` named the last environment's variables (multi-environment projects) | Fixed: the selected row's variable names are kept; two-environment status test added |
| R3-F2 | MEDIUM | Hybrid root `.gitignore` lacked `.validation/` | Fixed in the generator |
| R3-F3 | LOW | Generated ARCHITECTURE/ENGINEERING still said "GitHub CI validates"; `--ci none` docs mention `bitbucket-pipelines.yml` by name and ship ADR 0002 | Sentences fixed; remaining name-only mentions accepted (no broken link) |
| R3-F4 | LOW | Doctor/reference exemptions for CI files are global, not keyed on the chosen provider | Accepted; ADR 0007 wording is "kept consistent" for links that exist; follow-up |
| R3-F5 | LOW | Stack ids `*-bootstrap` passed offline but are denied in AWS | Fixed: reserved in the catalog loader, engine test added |
| R3-F6 | LOW | Bootstrap apply hard-codes the `WorkloadServicePrincipals` default | Accepted: documented coupling (change both together) |
| R3-F7 | LOW | Pipeline customization raised an uncaught `ValueError` | Fixed: converted to `GeneratorError` |
| R3-F8 | LOW | Simulator duplicates; no positive KMS fixture; some e2e checks weak (bypass names arbitrary; importability check independent of detach) | Simulator cleaned; KMS positive added to `valid-compute-baseline`; e2e weaknesses acknowledged in 08 |
| R3-F9 | LOW | Bitbucket pipeline generation lives in core `agentready.render` | Accepted for one consumer; candidate to move beside the template |

Verdict of the reviewer: coherent change set; fix R3-F1 and R3-F2 before committing (done);
no production-readiness claim while IAM condition evaluation, real token claims and
`get-template` output remain unverified in AWS.
