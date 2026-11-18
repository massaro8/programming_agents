# 0006 — Validated pipeline and guarded IAM bootstrap for CloudFormation

Status: Accepted (AR-CF-KT-001). Supersedes ADR 0004 only for "the Bitbucket runner
installs no Python"; every other ADR 0004 decision stands.

## Context
CF-AUDIT-001 audited a real project generated with the CloudFormation profile. Its
latest reference (ADR 0011 of that project) reinstated a credential-free validation step
after a deploy-only period, because local hooks were unset in practice (CF-RULE-046,
CF-RULE-094, LL-01/02). Its IAM Guard rules selected roles by logical ID, so an
administrator role with an arbitrary name passed (GAP-001); workload-role trust was
unchecked although the permissions boundary limits permissions, not trust (GAP-026); and
a pipeline bootstrap could escalate the deployment identity without a static check
(GAP-028). AgentReady's profile had no IAM rules and only an operator bootstrap stub.

## Decision
1. Bitbucket: every pipeline that deploys starts with a validation step that has no
   OIDC, no deployment environment and no credentials, runs on a digest-pinned Python
   image with pinned cfn-lint and checksum-verified Guard, and runs
   `python scripts/project.py check`. Deployment steps keep the AWS CLI image, Bash only,
   no installation. `scripts/pipeline_check.py` enforces this (CI-01…06); disabling CI
   validation is a project decision recorded by changing `VALIDATION_IN_CI` plus an ADR.
2. IAM Guard rules select resources by type and trust policy, never by logical ID, Sid or
   name; undeterminable forms fail. Rule sets are chosen by template location
   (`security` everywhere, `workload` for catalog stacks, `bootstrap` for
   `stacks/bootstrap/`). Guard 3.2.1 ignores `SuppressedRules`, so exceptions are reviewed
   policy changes with an ADR. `template_checks.py` covers what Guard cannot express.
3. The profile ships an operator-mode bootstrap: three deployment identities
   (OIDC deployment role, CloudFormation execution role, workload boundary) in
   `stacks/bootstrap/`, outside the catalog. `scripts/bootstrap.sh` runs the full static
   preflight before any AWS write and again before execution, binds the change set to the
   exact template and parameters, refuses destructive changes and enables termination
   protection. Human review between plan and apply is the default but optional
   (`deploy --authorize-deploy`). A CI-run bootstrap (five identities) is deferred.
4. The deploy engine resolves all selected stacks' parameters before the first change set.
   This is a preflight, not multi-stack atomicity.

## Verification
Fixture suite with declared-rule negatives and rule coverage, bootstrap tests with a fake
AWS CLI, engine tests on recorded change-set JSON, pipeline lint tests, generated-project
stress test and detach validation (docs/audits/AR-CF-KT-001/). No AWS call.

## Consequences
Validation steps need Python and network access in CI to install pinned tools. Projects
generated earlier are not rewritten. IAM rules may reject legitimate patterns (SAML,
cross-account partners) until an explicit, reviewed exception is written. Bitbucket
deployment-environment permissions remain outside the repository and must be verified
by the owner.
