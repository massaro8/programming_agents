# AR-CF-KT-001 — 06 · Generated project validation

## Generation

```bash
uv run agentready init <scratch>/stress/base --family cloudformation
```

Options: family `cloudformation`, profile `infrastructure` (default), no components. The
directory was in the session scratchpad, outside any real project. cfn-guard was placed in
the project's `.tools/bin` (the location `python scripts/project.py bootstrap` uses);
cfn-lint was on `PATH`. A local Git repository was initialised so the identifier scan uses
`git ls-files`. Script: `evidence/generated_project_stress.sh`; output:
`evidence/stress_report.txt`.

## Structure produced (190 files, excluding `.tools`)

```text
AGENTS.md  CLAUDE.md  README.md  bitbucket-pipelines.yml  .cfnlintrc  .agentready/manifest.toml
.agents/skills/ (9 canonical skills)   .claude/skills/ (thin adapters)
deployment/ environments.conf, bitbucket-pipelines.yml.example
docs/ ARCHITECTURE.md, adr/ (0000-0003), agent/ (index, standards incl. cloudformation,
      iam, ci-cd, security, testing; workflows), infrastructure/ENGINEERING.md, work/, verification.json
policies/ security.guard, workload.guard, bootstrap.guard
scripts/ 26 files (project.py, deploy.sh, cfn_lib.sh, bootstrap.sh, template_checks.py,
      pipeline_check.py, reference_check.py, identifier_scan.py, fixture_check.py, ...)
stacks/ catalog.conf, storage/artifacts.yaml, bootstrap/deployment-identities.yaml
tests/ engine/ (fake CLI, 13 recorded change sets), bootstrap/, fixtures/ (58 templates)
```

No `parameters/`, `pyproject.toml`, `uv.lock`, `src/` or pytest suite.

## Inspection

| Area | Result |
| --- | --- |
| Gate | `python scripts/project.py check` exit 0 without manual corrections |
| Doctor | `agentready doctor` healthy |
| Templates | cfn-lint + Guard (location rule sets) pass on `artifacts.yaml` and the bootstrap template |
| Pipeline | `pipeline_check: ok`; validation step digest-pinned, no credentials; deploy steps AWS CLI image, no installs |
| IAM | three identities, parameters only, OIDC placeholder refused by `bootstrap.sh plan` until replaced |
| Naming | stacks `<namespace>-<env>-<id>`, IAM paths `/<namespace>/<env>/{ci,cloudformation,workload}/` |
| Docs/instructions | `reference_check.py` clean; AGENTS.md links the three standards; push-to-deploy-branch rule stated |
| Skills | `cloudformation-change` includes the stack-development procedure |

## Adversarial tests (each on a fresh copy; no AWS)

| # | Injected error | Detected by | Result |
| --- | --- | --- | --- |
| 1 | Admin IAM role with unexpected logical ID in a catalog stack | Guard IAM-01 | PASS |
| 2 | Bounded workload role trusting a parameter-supplied principal | Guard IAM-05 | PASS |
| 3 | Manual first step on a branch pipeline | `pipeline_check` CI-01 | PASS |
| 4 | Deployment without prior validation | CI-06 | PASS |
| 5 | AGENTS.md citing `parameters/sandbox.json` | `reference_check` + `agentready doctor` | PASS (both) |
| 6 | Deployment role granted `iam:PutRolePolicy` in the bootstrap | Guard BST-02; `bootstrap.sh check` | PASS (both) |
| 7 | Bootstrap template enrolled in the catalog | catalog loader | PASS (after a harness fix; see note) |
| 8 | Account-like ARN in documentation | identifier scan; value not printed | PASS |
| 9 | `Export` added to a stack | TPL-01 | PASS |
| 10 | `bootstrap.sh` run from a custom pipeline | CI-07 | PASS |
| 11 | Later stack with an unresolvable parameter | `deploy.sh` preflight, zero change sets | PASS |
| 12 | Change set containing `Remove` (recorded JSON) | change-set gate; planned, never executed | PASS |
| 13 | Replacement on reviewed execute (recorded JSON) | change-set gate | PASS |

Note: a first stress run exposed four harness problems (stale codebase map before Guard,
missing query-helper variable, and a catalog row appended after a later stage that failed on
ordering instead of the bootstrap rule). Each failure reason was inspected; the harness was
corrected so every case asserts its specific message, then re-run.

## Golden baseline versus the reference project

| Aspect | Reference (`origin/dev`) | Generated | Assessment |
| --- | --- | --- | --- |
| Catalog-driven stacks, change sets, destructive gate | yes | yes, plus global preflight and JSON-tested gate | reusable standard adopted, improved |
| Validation step | `dev` only, digest-pinned Python | every deploying pipeline | broader by default (AD-05) |
| Deploy image | AWS CLI, tag-pinned | AWS CLI, exact tag (digest allowed) | same |
| IAM identities | 5 + delegated data-platform pair, CI-run bootstrap | 3, operator bootstrap | CI-run variant deferred |
| Guard | 24 rules, mostly by logical ID | 21 rules by type/trust/location | reference weakness not inherited |
| `parameters/` | removed, docs stale | absent, docs consistent | drift not inherited |
| Project specifics (Glue, SageMaker, Bedrock, Identity Center names, exports, accounts) | present | absent | correctly excluded |

## Detach

`agentready detach` → exit 0, `.agentready/` removed. With system Python, no `PYTHONPATH`
and no virtual environment, `agentready` is not importable and
`python scripts/project.py check` → exit 0. No generated file imports AgentReady (the word
appears only as the `.agentready/` path in exclusion lists).

## Residual issues

- Gate duration on Windows (~5 min for `check`; bootstrap tests 2.5 min).
- Behaviour against real AWS and Bitbucket not exercised.
