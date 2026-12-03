# AR-CF-HARDEN-002 — 03 · Architecture review

## Separation of concerns (as found, and after this work)

| Concern | Location | Assessment |
| --- | --- | --- |
| AgentReady core (CLI, generator, doctor, detach) | `src/agentready/` | AWS-agnostic except the CloudFormation family contract; new init options live in `render/options.py` and `render/ci_provider.py`, the CLI stays a thin dispatcher |
| AWS/CloudFormation profile | `src/agentready/templates/cloudformation/template/` | Self-contained: templates, Guard rule sets, Bash engine, Python checks; generated projects never import AgentReady |
| CI provider integration | `bitbucket-pipelines.yml`, `deployment/bitbucket-pipelines.yml.example`, `scripts/pipeline_check.py`, `.github/workflows/ci.yml`, `docs/infrastructure/OIDC_BITBUCKET.md` | Now rendered per `--ci`; before this work every project had both Bitbucket and GitHub files |
| Deployment engine | `scripts/deploy.sh`, `scripts/cfn_lib.sh` | Provider-specific only in the identity step (Bitbucket token and variables); everything after authentication is provider-neutral |
| Validators | `scripts/template_checks.py`, `pipeline_check.py`, `fixture_check.py`, Guard files | Reused by the bootstrap preflight and, through the receipt, by the engine; no duplicated rule logic |
| Configuration | `deployment/environments.conf`, `stacks/catalog.conf` | Plain ordered manifests; no orchestrator introduced |
| Documentation and agent instructions | `AGENTS.md`, `docs/START_HERE.md`, `docs/infrastructure/*`, standards | One onboarding path; provider guide only for the chosen provider; links checked by `reference_check.py` |

## CI provider adapter

```
deploy.sh
  ├─ provider-neutral: catalog, receipt, environment config, preflight, change sets, gates
  └─ identity step (adapter): branch/environment variables, OIDC token → web identity file
       ├─ Bitbucket Pipelines   implemented (oidc: true + deployment:)
       ├─ GitHub Actions        validation workflow only; deployment adapter not implemented
       └─ future providers      need: token acquisition, branch/env variables, pipeline lint, guide
```

A real adapter interface was not extracted into code: there is one implementation, and
AGENTS.md forbids abstractions before two real consumers. The boundary is documented (ADR
0007) and is a single block of `deploy.sh` (credential isolation, token file, identity check).
GitHub deployment was not implemented because it cannot be verified end to end without a
GitHub runner and an AWS account; shipping it unverified would contradict the "no fictitious
adapters" requirement.

## Environments

- Any number of environments (max 6 at init; unlimited by hand), each with branch, account
  variable, region, role variables and namespace in `environments.conf`.
- Same or separate accounts are both supported: account IDs are per-environment variables and
  the engine checks the assumed identity's account. Multi-account is recommended for
  production, not imposed.
- Isolation: per-environment roles, IAM paths `/<ns>/<env>/…`, stack prefixes
  `<ns>-<env>-`; overlapping prefixes are now refused.
- Pipeline: first environment deploys automatically on its branch, later ones require a manual
  trigger; Modify changes always need the execute-reviewed pipeline with the exact ARN.

## Stack scalability

The ordered catalog (stage, id, template, environments, trigger) stays sufficient: the global
preflight resolves every selected stack's parameters before the first change set, outputs are
wired by name, ambiguity fails. Failure behaviour is unchanged and explicit: execution-time
failures can leave earlier stacks updated (no multi-stack atomicity is promised). Growth
limits: inline template size (51 200 bytes), one region per environment, linear output
lookup; none is reached by the shipped profile.

## Changes made for maintainability

- One receipt format shared by Python (writer) and Bash (`sha256sum --check`), no new tool.
- `bootstrap.sh` gained `status` and `provider` modes instead of a new setup script.
- Guard: three small rules plus a false-positive fix, each with fixtures.
- Docs: setup prose moved out of `ENGINEERING.md` into task-oriented guides; ENGINEERING.md
  keeps contracts.

## Rejected options

| Option | Reason |
| --- | --- |
| Run cfn-lint/Guard inside the deploy image | The AWS CLI deploy image has no Python/Guard; installing tools in OIDC steps is forbidden (CI-03) |
| Signed receipts | Needs key management; the threat is accidental bypass, deliberate bypass needs repository write access anyway |
| Orchestrator / dependency graph for stacks | The ordered manifest plus preflight covers current needs |
| Bitbucket-independent bootstrap template | Condition keys cannot be parameters; a provider-specific identity template is the honest form until a second adapter exists |
