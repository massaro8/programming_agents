# AR-CF-HARDEN-002 — 08 · Generated project end-to-end test

Script: `evidence/e2e_scenarios.sh <scratch> <cfn-guard>`; output: `evidence/e2e_report.txt`.
Projects were generated with the CLI from the working tree, in a scratch directory, with
cfn-guard 3.2.1 in `.tools/bin` and cfn-lint 1.57.2 on PATH, Windows 11 + Git Bash. Every
`aws` call in scenarios D/E resolves to the bundled offline simulator; no AWS account was used.
Final run: **39 PASS, 0 FAIL**, 52 min (machine shared with other test runs).

| Scenario | Command / setup | Verified | Result |
| --- | --- | --- | --- |
| A — no CI | `init --family cloudformation --ci none` | no pipeline, no `.github`, no Bitbucket guide; full `project.py check`; doctor healthy; summary says no CI | PASS |
| B — Bitbucket | `--ci bitbucket --bitbucket-workspace example-workspace --aws-region eu-west-1 --environments dev,cert` | placeholder filled; Bitbucket guide present and GitHub workflow absent; `environments.conf` rows; full check (cfn-lint, Guard, 63 fixtures (7 positive, 56 negative, 25 Guard rules covered), engine tests, 91 bootstrap tests, pipeline lint, references, identifiers); receipt written; doctor healthy; next steps printed | PASS |
| C — multiple environments | `--environments dev=develop,stage=release/stage,prod=main --aws-region eu-central-1`; `--environments prod,prod-dr` | pipeline lint; later environments manual; per-environment OIDC test pipelines; branch mapping; overlapping prefixes refused at init with nothing written; doctor healthy | PASS |
| D — existing AWS configuration | `bootstrap.sh status/provider` with simulator reporting an existing provider and stack | status proposes no creation; provider reused (no create call); provider lacking the audience is not modified | PASS |
| E — invalid OIDC | `bootstrap.sh plan` with wrong issuer, wrong audience, repository-wide subject, `*` subject, provider in another account | each refused before any change set | PASS |
| F — direct deployment | `bash scripts/deploy.sh plan dev artifact-storage --authorize-plan` run directly | valid receipt accepted then later checks stop; template edited after validation refused; missing receipt refused; arbitrary env variables do not bypass | PASS |
| G — detach | `agentready detach`, then system Python | metadata removed; `agentready` not importable; `project.py check` passes | PASS |
| H — other profiles | Hybrid `--with cloudformation --ci none`; Python family with `--ci` | Hybrid healthy, keeps Python CI, no Bitbucket files; Python rejects CloudFormation-only options. Python profiles: full pytest suite (07) | PASS |

## Issues found by the scenarios and fixed

1. Bootstrap test anchors (`escalate.py`) did not match the hardened template → updated.
2. Bootstrap tests assumed the workspace placeholder; projects generated with
   `--bitbucket-workspace` failed five cases → the harness resets the placeholder per case.

## What these tests do not prove

Real STS acceptance/rejection of Bitbucket tokens, IAM condition-key evaluation, CloudFormation
API output formats (`get-template` text for YAML bodies, `RoleARN` of a `REVIEW_IN_PROGRESS`
stack) and Bitbucket UI behaviour. See the sandbox plan in 10_FINAL_HANDOFF.md.

## Strength of individual checks

The final review (09, R3-F8) noted that three checks are weak: "no environment-variable bypass"
tries invented variable names (the code has no override variable to try, so it documents intent
rather than proving absence); "agentready not importable" would also pass before detach; "current
receipt accepted" only shows the later failure is not receipt-related. The receipt behaviour
itself is covered by the engine tests (missing, stale, incomplete, malformed receipt; forged
change-set template).
