# AR-CF-KT-001 — 04 · Template and profile changes

Template root: `src/agentready/templates/cloudformation/template/` (CloudFormation family;
Hybrid composes the same assets under `infrastructure/`).

## New files in generated CloudFormation projects

| Path | Purpose | Ownership |
| --- | --- | --- |
| `stacks/bootstrap/deployment-identities.yaml` | OIDC deployment role, CloudFormation execution role, workload boundary (parameters only, no identifiers) | project-owned |
| `policies/workload.guard`, `policies/bootstrap.guard` | Location-specific Guard rule sets | project-owned |
| `scripts/template_checks.py` | TPL-01…04; rule-set selection; bootstrap preflight entry point | project-owned |
| `scripts/pipeline_check.py` | Bitbucket lint CI-01…06 | project-owned |
| `scripts/reference_check.py`, `scripts/identifier_scan.py` | Rendered from core modules (`agentready.doctor.references`, `agentready.identifier_scan`); no AgentReady import | project-owned |
| `tests/bootstrap/{run.sh,aws-fake.sh,escalate.py,tools.py}` | Offline bootstrap regression suite | project-owned |
| `tests/engine/changesets/*.json`, `tests/engine/changeset_query.py` | Recorded change sets + evaluator of the engine's exact queries | project-owned |
| `tests/fixtures/{iam-*,trust-*,workload-*,bootstrap-*,valid-*}.yaml` | 26 new Guard fixtures with declared rule and rule set | project-owned |
| `docs/agent/standards/{cloudformation,iam,ci-cd}.md` | Profile standards | shared |
| `docs/adr/0003-validated-pipeline-and-guarded-bootstrap.md` | Profile decision record | project-owned |

## Removed

- `parameters/sandbox.json` (and the `parameters/` directory): read by no script; every
  standard described it as a live input (GAP-005, ASIA ADR 0002 removed it).

## Changed behaviour (defaults)

| Area | Before | After |
| --- | --- | --- |
| Bitbucket pipeline | Deploy-only; `cert` started with an offline catalog step | Validation step (no credentials, digest-pinned Python) first in `dev`, `cert` and deploying custom pipelines; deploy steps unchanged (AWS CLI image, no installs); read-only OIDC tests unchanged |
| `scripts/bootstrap.sh` | Refusal stub | Guarded operator procedure: `check`, `plan`, `apply`, `deploy` |
| Catalog loader | Any `stacks/**` template | Rejects `stacks/bootstrap/` rows |
| `deploy.sh` batch modes | Parameters resolved per stack inside the loop | Read-only `preflight` over all selected stacks before the first change set |
| Guard | 3 rules (S3, ingress, TLS) on every template | 3 rule files, 14 rules (+1 shared parameterized rule), by location; IAM by type and trust |
| Fixture check | Exit code + "FAIL" text | Guard JSON must name each declared rule; every rule needs a negative fixture |
| `project.py check` stages | governance, contracts, catalog, syntax, lint, Guard, engine, fixtures | + references, identifiers, template checks, pipeline, bootstrap tests |
| `docs/verification.json` | — | required stages include the new ones (DOCS kind: references, identifiers) |
| Agent docs | `parameters/`, `standards/python.md`, `context --next`, `uv.lock`, "deploy-only", ASIA name in ADRs | Removed; AGENTS.md links the three standards and states "push to a deploy branch = deploy" |
| `context` verify hint | `uv run python scripts/project.py check` in every family | family-aware (`VERIFY_COMMAND`) |
| Routes | FEATURE/SECURITY standards generic | CloudFormation FEATURE → cloudformation/iam/testing; SECURITY → security/iam |

## Core (all families)

- `agentready doctor` `guidance.references` now covers AGENTS.md, CLAUDE.md,
  `docs/agent/**/*.md` and skills: links, backticked paths, `project.py` subcommands and
  known options. Python family `check` gains `references` and `identifiers` stages.
- `infrastructure_tools.find_yaml_python` locates the cfn-lint interpreter for YAML checks.
- `profiles.EVOLUTION_SHARED` lists the two new scripts so older generated repositories
  are not reported as broken by the doctor.

## Compatibility and migration

- Existing generated repositories are never rewritten. To adopt: copy the new policies,
  scripts, tests and standards, add the stages, and run `python scripts/project.py check`.
  Expect existing IAM templates to need trust/boundary fixes.
- Four-column catalogs still load. A catalog row under `stacks/bootstrap/` now fails.
- Projects that deliberately keep deploy-only Bitbucket must set `VALIDATION_IN_CI = False`
  in `scripts/pipeline_check.py` and record an ADR.
- CI validation needs outbound network in the validation step (pip, Guard download).
- New options: none at `agentready init`; behaviour is chosen by editing project-owned
  files (pipeline policy constant, bootstrap mode per run).
