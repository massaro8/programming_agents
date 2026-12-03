# 0007 — Guided CloudFormation initialization, CI provider selection and direct-deployment guard

Status: Accepted (AR-CF-HARDEN-002). Extends ADR 0006.

## Context
A generated CloudFormation project shipped a Bitbucket pipeline and a GitHub workflow at the
same time, required hand-editing a workspace placeholder and environment rows, and gave no
ordered onboarding path from generation to the first reviewed change set. The deploy engine
trusted the pipeline to have validated its inputs (see the generated project's ADR 0004).

## Decision
1. `agentready init` gains `--ci {bitbucket,github,none}` (default `bitbucket`),
   `--bitbucket-workspace`, `--aws-region`, `--environments name[=branch],...` and `--guided`
   (interactive prompts for the same values; refuses without a TTY). Only the selected
   provider's files and guides are rendered. Account IDs, repository UUIDs and role ARNs are
   never asked for or written: they stay CI variables.
2. Bitbucket is the only provider with a deployment adapter. `--ci github` renders a
   validation-only workflow and documents that deployment is unsupported; `--ci none` renders no
   CI. A future provider is an adapter for the identity step of `scripts/deploy.sh` plus its own
   pipeline lint and guide; it must not reuse Bitbucket trust rules.
3. Generated projects ship `docs/START_HERE.md` (stages labelled automatically generated,
   manual configuration, optional automation, verification, expected result),
   `docs/infrastructure/AWS_SETUP.md`, `TROUBLESHOOTING.md` and, for Bitbucket only,
   `OIDC_BITBUCKET.md`. `scripts/reference_check.py` keeps them consistent with the files present.
4. The engine refuses to plan or execute without a validation receipt matching the deployment
   inputs; executes reviewed change sets only with the validated template; pins the OIDC subject
   to one repository and one deployment environment.

## Consequences
The default CloudFormation project no longer contains `.github/workflows/ci.yml`. Existing
generated projects are user-owned and are not changed. Behaviour that depends on AWS
(condition keys, OIDC token claims) is verified offline only; a sandbox plan is documented in
`docs/audits/AR-CF-HARDEN-002/`.

## Provider-aware checks
The chosen provider is already recorded in the removable manifest (`[initialization] ci`), so
no new metadata exists. `agentready doctor` and `reference_check` derive which CI files are
required from it (`ci_optional_paths` in `doctor/references.py`): the chosen provider's files
are required, other providers' files may be absent and may be cited in guidance, and the Hybrid
Python workflow is always required. Unknown choice keeps the lenient behaviour: no manifest
(detached) or an infrastructure manifest without `[initialization]` exempts every provider
file; a pure Python manifest exempts none. A test keeps the sets equal to
`ci_provider.excluded_files`.

R3-F9 (move Bitbucket pipeline generation next to the template): not moved. `ci_provider`
also owns provider selection, summaries and manifest metadata that are not Bitbucket-specific,
and the generator imports it by that name; the Bitbucket text edits are small and anchored to
the template by tests, so moving them would split one cohesive module for little isolation.
Revisit when a second provider gains a deployment adapter.
