# W008 — Deploy only Bitbucket pipeline

Type: FEATURE
Status: DONE
Verification evidence: REQUIRED

## Normative specification

### Objective
Generate the requested generic deploy-only Bitbucket pipeline for CloudFormation and Hybrid, using Bash/AWS CLI/OIDC with no Python, pip or uv in Bitbucket.

### Context
The user's explicit follow-up supersedes W007's validation-only Bitbucket default. Preserve local Python/Hybrid checks and the separate reviewed change-set path.

### Functional requirements
- AWS CLI image, shallow clone, step anchors, dev branch, manually gated cert deployment, custom manual selection and OIDC tests.
- Compatible no-argument, --manual and --auth-only engine entry points; auto/manual catalog selection.
- No automatic Modify execution, replacement/deletion or IAM bootstrap; retain exact-ARN reviewed execution.

### Inputs / outputs
Bundled pipeline, catalog, Bash engine and generated CloudFormation/Hybrid repositories.

### Public contract and compatibility
Four-column catalogs remain accepted as auto; new catalog has an optional fifth auto/manual column. Existing real projects are untouched. Python minimal stays unchanged.

### Constraints
- No live AWS, deployments, push or production dependencies. Preserve existing work.

### Non-goals
- Removing Python from local governance or Hybrid application development.

### Acceptance criteria
- Both generated Bitbucket files use the AWS CLI image/anchors/OIDC and contain no Python, pip, uv, lint or Guard installation.
- Bash-only engine tests prove trigger selection, manual rejection, OIDC-only mode and reviewed Modify boundary using fake AWS.
- Packaged generation, doctor, detach and targeted source checks pass.

### Manual validation
Define before editing: targeted generation tests and fake-AWS engine, Ruff/format/mypy/map, wheel build and packaged CloudFormation/Hybrid/Python regression.

## Documentation impact

README: UPDATED
ARCHITECTURE: UPDATED
ADR: UPDATED
OTHER: UPDATED

## Changelog

Summary: Generic deploy-only Bash/AWS CLI Bitbucket pipeline with compatible trigger selection.
User impact: USER_VISIBLE
Breaking: YES
Migration: Existing projects unchanged; new Bitbucket defaults deploy configured auto additions. Four-column catalogs remain supported.

## Implementation record

### Result
COMPLETE

### Files changed
CloudFormation pipeline, Bash deployment/catalog engine, fake-AWS regressions and documentation; Hybrid renderer and ADR composition; generation tests; root architecture/ADR and work indexes.

### Dependencies added/changed
None.

### Verification performed
13 targeted source tests passed (CloudFormation standard, composition, CloudFormation and lifecycle). Offline fake-AWS engine passed. Ruff, format and mypy passed. Wheel/sdist built; isolated wheel generation, doctor and detach passed for CloudFormation, Hybrid and Python minimal. Final governance checks and receipt recorded in docs/verification/W008.json. No live AWS calls or deployment performed.

### Design decisions
Bash/AWS CLI Bitbucket; optional fifth catalog trigger; reviewed Modify execution retained.

### Deviations or blockers
No live AWS or deployments authorized. Bitbucket forbids a manual first step.

### Follow-up candidates
User configures accounts, environments, roles and manual stack choices.

### AgentReady observations
Python remains local governance and Hybrid application tooling, outside Bitbucket deployment runner.
