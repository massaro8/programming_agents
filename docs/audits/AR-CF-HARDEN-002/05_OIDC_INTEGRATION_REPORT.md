# AR-CF-HARDEN-002 — 05 · OIDC integration report

Operational guides (the authoritative user procedure) live in generated projects:
`docs/infrastructure/OIDC_BITBUCKET.md`, `docs/infrastructure/AWS_SETUP.md`,
`docs/infrastructure/TROUBLESHOOTING.md`, `docs/START_HERE.md`. This report records what was
implemented and verified.

## Bitbucket → AWS: values and where they go

| Value | Source (Bitbucket UI) | Used in |
| --- | --- | --- |
| Workspace slug | Workspace URL | `--bitbucket-workspace` → condition-key prefix in `stacks/bootstrap/deployment-identities.yaml`; issuer of the IAM provider |
| Issuer / identity provider URL | Repository settings → Pipelines → OpenID Connect | `bootstrap.sh provider` (`https://api.bitbucket.org/2.0/workspaces/<ws>/pipelines-config/identity/oidc`) |
| Audience `ari:cloud:bitbucket::workspace/{uuid}` | Same page | `BOOTSTRAP_OIDC_AUDIENCE` → provider client ID and trust `aud` (StringEquals) |
| Repository UUID, deployment environment UUID | Same page (example payload / environment selector) | `BOOTSTRAP_OIDC_SUBJECT` = `{repo}:{env}:*` → trust `sub` (StringLike) |
| Role ARNs | Bootstrap stack outputs | Deployment variables named in `environments.conf` |
| Account ID | AWS account | Deployment variable named in `environments.conf` |

## Trust policy (generated)

```yaml
Principal: { Federated: <OidcProviderArn parameter> }
Action: sts:AssumeRoleWithWebIdentity
Condition:
  StringEquals: { api.bitbucket.org/2.0/workspaces/<ws>/pipelines-config/identity/oidc:aud: <OidcAudience> }
  StringLike:   { api.bitbucket.org/2.0/workspaces/<ws>/pipelines-config/identity/oidc:sub: <OidcSubject> }
```

Static guarantees `[code]`: provider ARN of the expected account and of the template's issuer;
audience pattern; subject exactly one repository and one deployment environment with only the
step UUID wildcarded; Guard IAM-05 (`trust-oidc-without-sub`, `trust-oidc-wildcard-sub`,
`review-trust-oidc-qmark-sub`) and TPL-04/TPL-06 for parameters used as subject or federated
principal.

## Pipeline

- Validation step: no OIDC, no deployment, token variables unset, static keys refused,
  digest-pinned image; publishes `.validation/**`.
- Deploy steps: `oidc: true`, `deployment: <env>`, AWS CLI image, no installs; `deploy.sh`
  writes the token to a 0600 file in a private temp dir removed on exit, isolates AWS config
  and endpoints, refuses inherited credentials, verifies account and assumed-role name, never
  prints the token.
- `test-<env>-oidc` custom pipeline: authentication and identity only.
  Authorization checks are separate: `deploy.sh inspect <env>` (read) and the first `plan`
  (write to change sets).

## Fixtures and tests for wrong configurations (Scenario E)

| Wrong configuration | Detected by | Evidence |
| --- | --- | --- |
| Issuer of another provider (provider ARN for GitHub issuer) | bootstrap.sh before AWS | `tests/bootstrap/run.sh` "provider ARN of another issuer" |
| Wrong audience form | template pattern + bootstrap.sh | "audience of another provider" |
| Repository-wide subject (any environment/step) | template pattern + bootstrap.sh | "repository-wide subject" |
| Wildcard inside UUID | template pattern + bootstrap.sh | "subject wildcard inside the repository UUID" |
| Wildcard/absent `sub`, `?` wildcards, external IdP in any stack | Guard IAM-05 | fixtures listed above |
| Provider in another account | bootstrap.sh | "provider in another account" |
| Changing repository or environment UUID after deployment | STS evaluation (the `sub` no longer matches) | `[AWS]` not testable offline |

Offline tests prove that misconfigurations are refused **before** reaching AWS; they do not
prove how STS evaluates a real token.

## Existing AWS configuration (Scenario D)

`bootstrap.sh status` reports an existing provider as OK and never proposes recreating it;
`provider --authorize-create` reuses an existing provider, refuses to modify one that lacks the
audience (shared configuration), and handles `EntityAlreadyExists` races. An existing bootstrap
stack is reported and updated only through plan/apply (change set, no Remove/Replace).
Existing roles not created by the bootstrap are not adopted automatically: the user may put
their ARNs in the deployment variables; the engine then checks only account, role name and
the stack's RoleARN.

## GitHub Actions

Implemented: `--ci github` renders the validation-only workflow (`python scripts/project.py
verify` with pinned cfn-lint and checksum-verified Guard). Not implemented: GitHub OIDC
deployment (issuer `token.actions.githubusercontent.com`, audience `sts.amazonaws.com`,
`id-token: write`, `sub` `repo:ORG/REPO:environment:NAME`). It would need its own trust
pattern, token acquisition in `deploy.sh`, workflow lint equivalent to `pipeline_check.py`
and verification on a real runner. Bitbucket rules are not reused for GitHub.
