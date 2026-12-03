# AR-CF-HARDEN-002 — 04 · Guided initialization

## Behaviour (as implemented)

```bash
# Non-interactive (CI-friendly); every value optional, offline, no AWS call
agentready init <dir> --family cloudformation \
  --ci bitbucket --bitbucket-workspace <slug> \
  --aws-region eu-west-1 --environments dev,cert          # name[=branch],...

# Interactive: asks the same questions; flags pre-fill; refuses without a TTY
agentready init <dir> --family cloudformation --guided

# Hybrid: the same options apply to the CloudFormation component
agentready init <dir> --family python --with cloudformation --ci none
```

| Choice in the requested journey | Implementation |
| --- | --- |
| Project name / profile | Target directory name; `--family cloudformation` or `--with cloudformation` |
| AWS account ID | Deliberately **not asked**: it is a per-environment CI variable; the identifier scan forbids account IDs in the repository |
| Region, environments | `--aws-region`, `--environments` → active rows in `deployment/environments.conf`; validated (format, uniqueness, ≤6, non-overlapping prefixes) before anything is written |
| CI/CD provider | `--ci bitbucket` (default) / `github` (validation only) / `none`; only the selected provider's files and guide are rendered |
| Authentication | OIDC only (static keys are refused by the engine and by pipeline lint) |
| IAM configuration (generate / existing / later) | Not a flag: the bootstrap template is always generated; `bootstrap.sh status` detects existing provider and stack; existing roles can be used by setting their ARNs as variables; "later" = do nothing, the project validates offline |
| Bootstrap mode (docs / scripts / plan) | Always both: guides plus `bootstrap.sh check | status | provider | plan | apply | deploy`; `status` is the read-only setup plan |
| Validation | `python scripts/project.py check` locally; `test-<env>-oidc` for AWS authentication |
| Documentation | `docs/START_HERE.md` (always), `docs/infrastructure/AWS_SETUP.md`, `TROUBLESHOOTING.md`, `OIDC_BITBUCKET.md` (Bitbucket only) |

Fewer flags than the requested journey: the IAM and bootstrap "modes" would only select which
documents and scripts to omit, and omitting them removes the safe path rather than adding
choice. The account ID is excluded on purpose (privacy, identifier scan).

## First-run output (real, `--ci bitbucket --bitbucket-workspace example-workspace --aws-region eu-west-1 --environments dev,cert`)

```text
Created project at <dir>
PROJECT INITIALIZED
Profile: AWS CloudFormation
CI provider: Bitbucket
Authentication: Bitbucket OIDC
AWS environments: dev (eu-west-1), cert (eu-west-1)
Next steps:
1. Review the project configuration: deployment/environments.conf and stacks/catalog.conf.
2. Run the local validation: python scripts/project.py check
3. Configure Bitbucket OIDC: enable Pipelines, create the deployment environments and note the audience and UUIDs (docs/infrastructure/OIDC_BITBUCKET.md).
4. Plan the AWS setup (read only): bash scripts/bootstrap.sh status dev (docs/infrastructure/AWS_SETUP.md).
5. Configure the AWS identity provider if missing: bash scripts/bootstrap.sh provider dev --authorize-create
6. Create the IAM deployment roles: bash scripts/bootstrap.sh plan dev --authorize-plan, review the change set, then apply it.
7. Configure the Bitbucket deployment variables (DEV_ACCOUNT, DEV_DEPLOYMENT_ROLE, DEV_EXECUTION_ROLE).
8. Verify AWS authentication: run the custom pipeline test-dev-oidc (identity only, not a permission proof).
9. Review the first change set: enable a stack for the environment in stacks/catalog.conf and push to its branch (a push is a deployment).
10. Follow docs/START_HERE.md: every step with its expected result.
```

Every path and command in the summary is checked against the generated project by
`tests/test_guided_init.py::test_summary_mentions_only_existing_paths`.

## Setup planning (`bash scripts/bootstrap.sh status <env>`)

Read-only, operator credentials. Reports, one line each: operator account; workspace
placeholder; IAM OIDC provider (exists → reuse, missing → `provider` command); the three
`BOOTSTRAP_OIDC_*` values; bootstrap stack state and termination protection; account-level S3
Block Public Access; CI variables; the `test-<env>-oidc` verification. Labels: `OK`, `CREATE`
(automatable, command given), `MANUAL` (console/CI action), `VERIFY`, `BLOCKED`. Resource
creation is always a separate explicit command (`provider --authorize-create`,
`plan --authorize-plan`, `apply --authorize-execution <arn>`).

## Files and modules

- `src/agentready/render/options.py`: `InitOptions`, validation, guided prompts (injectable
  input), namespace derivation.
- `src/agentready/render/ci_provider.py`: per-provider file exclusions, pipeline generation for
  configured environments (first automatic, later manual; per-environment OIDC test and
  execute-reviewed pipelines), `environments.conf` rows, workspace substitution, manifest
  `[initialization]` table, Copier variables, the summary.
- `src/agentready/cli.py`: flags and the TTY check only.
- Doctor and reference checker treat unselected provider files as optional.

## Not done / limits

- `deployment/bitbucket-pipelines.yml.example` and `docs/infrastructure/environments.json`
  keep their `sandbox` samples when custom environments are chosen.
- A single region for all environments at init (per-environment regions are edited by hand).
- No GitHub deployment adapter.
