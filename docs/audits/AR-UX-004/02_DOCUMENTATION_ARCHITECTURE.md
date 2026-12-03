# AR-UX-004 — 02 · Documentation architecture

## Entry points

| Project | Entry point | Why |
| --- | --- | --- |
| AWS CloudFormation, Hybrid | `docs/START_HERE.md` | The single operator path from generation to the first reviewed change set; it also indexes every other guide |
| Python application | `README.md` (Getting started), `AGENTS.md` for agents | No external setup exists; a separate START_HERE would duplicate the README |

The post-init report and `python scripts/setup_status.py` both point to these entry points. The report doesn't repeat the procedure.

## Two levels (AWS projects)

| Level | Documents | Content |
| --- | --- | --- |
| Operator (what to do) | `docs/START_HERE.md`, `docs/infrastructure/AWS_SETUP.md`, `docs/infrastructure/OIDC_BITBUCKET.md` (Bitbucket only), `docs/infrastructure/TROUBLESHOOTING.md` | Quick start, configuration, AWS and IAM setup, OIDC, variables, deployment, errors |
| Engineering (how and why) | `docs/infrastructure/ENGINEERING.md`, `ARCHITECTURE.md`, standards (`docs/agent/standards/`, Hybrid `docs/infrastructure/standards/`), ADRs, `AGENTS.md` | Contracts, standards, security, quality gates, decisions, agent workflows |

START_HERE now opens with:
- **Where am I?**: `setup_status.py`;
- a stage table that marks the stages that change AWS or deploy;
- a documentation map of both levels.

The per-CI "deeper guides" link lists were removed: they duplicated the map.

## Sources of truth and context-aware generation

- **Choices:** the CLI options, persisted in `.agentready/manifest.toml [initialization]` (removable) and rendered by copier variables (`ci`, `environments`, `aws_region`, `namespace`, `bitbucket_workspace_configured`).
- **Hybrid paths:** new copier variable `infrastructure_prefix`. START_HERE uses `{{ infra }}` for every infrastructure path and is excluded from the post-render text rewriting. This replaces the `deployment/` text substitution added in AR-CF-FINAL-003, which would have needed an entry for every new path.
- **Provider-specific content:**
  - Bitbucket gets OIDC_BITBUCKET.md, the 7-stage path and the procedure table.
  - GitHub states "validation only, no deployment adapter".
  - None generates no Bitbucket procedure.
  - Environments given at init appear by name, with branch and region.
- **Setup state:** derived each time from files by `scripts/setup_status.py`. Nothing is persisted, and no token, account ID or secret is stored or printed (12-digit numbers are masked in `--aws` output).

## AWS / Bitbucket onboarding

OIDC_BITBUCKET.md gains a "Procedure at a glance" table covering 11 steps, one per row. Each row gives:
- goal;
- prerequisite;
- action and where;
- impact (offline, read-only, changes Bitbucket, changes AWS, deploys);
- expected result and how to verify;
- common error, linked to its TROUBLESHOOTING entry.

The steps are:
1. read the Bitbucket identifiers;
2. create the deployment environments;
3. know the AWS account and region;
4. create or reuse the provider;
5. pin the trust policy;
6. create the roles;
7. check the permissions;
8. set the variables;
9. verify the login;
10. run the first validation;
11. prepare the first deployment.

The location of the OIDC settings ("Pipelines > OpenID Connect" in repository settings), the `BITBUCKET_STEP_OIDC_TOKEN` variable and `oidc: true` were re-checked on the Atlassian page "Integrate Pipelines with resource servers using OIDC" on 2026-11-19. The token lifetime is not documented there and stays a sandbox item. Issuer, audience and subject are stated as Bitbucket-specific.

## Checks (deterministic, no rendering)

`tests/test_docs_contract.py`: 12 tests, 0.07 s, part of the FAST tier.
- START_HERE cites no un-prefixed infrastructure path (the AR-CF-FINAL-003 Hybrid regression).
- Every quoted `OIDC identity verified…` message matches `deploy.sh`. This regression was found here: 2 guides still quoted the pre-FINAL-003 message.
- Every `scripts/*` cited by the guides and by `setup_status.py` exists.
- Every `bootstrap.sh <mode>` cited exists in `bootstrap.sh`.
- Every `*-<env>*` pipeline cited exists in the pipeline or its example.
- Every START_HERE stage cited by `setup_status.py` exists.
- Every `TROUBLESHOOTING.md#anchor` exists.

Plus the existing rendering checks:
- `reference_check` (START_HERE in scope since AR-CF-FINAL-003);
- fresh-project reference tests for CloudFormation and Hybrid with every CI;
- the doctor.
