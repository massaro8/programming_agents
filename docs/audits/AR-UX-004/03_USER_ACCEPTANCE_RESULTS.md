# AR-UX-004 — 03 · User acceptance results

## Method

An independent agent played a newcomer. It received only:
- the starting command (`uv run agentready --help`);
- the CLI;
- the generated projects;
- seven concrete goals.

It was told not to read the tool's source, tests or docs, and not to contact AWS. It drove the wizard by piping answers. It ran `python scripts/project.py bootstrap` once.

Projects were generated under the session scratchpad (`uat/a`, `b`, `c`, `d`). The test ran on the wizard before the review and UAT fixes listed below.

## Scenarios

| Scenario | Questions | Documents needed | Result |
| --- | --- | --- | --- |
| A Python application, guided | 3 | 2 (README, AGENTS) | Created; `project.py status` OK offline |
| B CloudFormation + Bitbucket, AWS deferred | 4 | 6 | Created; **first local validation reached: `bootstrap` 391 s** (pinned tool install + cfn-lint, Guard, 94 bootstrap tests, 7+67 fixtures, receipt) |
| C Hybrid | 4 | 2 | Created; 16 wrong paths in the infrastructure guides (fixed, see below) |
| D Non-interactive flags | 0 | 0 | Created; "dev and prod both from `main`" not expressible, unclear error (fixed message) |
| E Invalid answers | — | — | Every invalid answer was re-asked with a fix hint. Cancel (`q`, cancel at the summary, end of input) wrote nothing in every case (verified with `ls`) |
| F What next? | — | 2 | Next steps clear; the init report and `setup_status.py` were consistent but surprising while bootstrap was running |
| G Bitbucket/AWS onboarding without AWS | — | 5 | The values and where to find them, the order and the AWS-changing steps were identified. 0 broken links or anchors; 5 contradictions (fixed, see below) |

## Measured

| Metric | Value |
| --- | --- |
| Questions (A/B/C quick start) | 3 / 4 / 4 |
| Time to first local validation (B, Windows, first run) | ≈6.5 min (`bootstrap` 391 s) |
| Documents needed (A/B/C/D) | 2 / 6 / 2 / 0 |
| Manual corrections (B, quick start) | 3 files by hand (environments.conf, workspace, pipeline) |
| Unclear steps (B/G) | 6 |
| Invalid references (B) | 0 broken links; 1 stale comment; Hybrid C: 16 wrong paths |

## Findings and resolution

| ID | Sev. | Finding | Resolution |
| --- | --- | --- | --- |
| H1 | HIGH | Pipeline pre-wired for `dev`/`cert`, sample row `sandbox`, START_HERE example `dev`: three naming schemes; a `sandbox` row passed every check and would never deploy | Sample row is now `dev`. START_HERE stage 3 explains the pre-wired names and what to rename. **`setup_status.py` gains "pipeline environments"**: FAILED, exit 1, when a configured environment has no branch pipeline or deployment step (reproduced on the UAT project) |
| H2 | HIGH | Stage 4 marked "AWS: none" but verified with `bootstrap.sh status` (needs credentials). OIDC procedure ran the provider before the workspace was set. Two vs three `BOOTSTRAP_OIDC_*` | Stage 4 verifies offline with `bootstrap.sh check`; stage 5 is "read-only check, then changes the account". Procedure rows reordered: trust inputs (offline) before the provider (read-only, then write). The provider-ARN export is explained |
| H3 | HIGH | Hybrid infrastructure guides cited `deployment/…` without `infrastructure/`; Hybrid README said "no Python application" | Generator rewrites `deployment/` like the other infrastructure roots; README is Hybrid-aware. 0 reference problems in the rendered variants; no double prefix |
| H4 | HIGH | `dev,prod` from `main` not expressible; error "branches must be unique" unexplained; `=branch` syntax absent from `--help` | By design: one branch per environment. The message now explains the rule with an example; `--help` and the wizard show `dev,prod=main`; START_HERE states the rule |
| M1 | MED | Quick start defers every AWS value | Intended (progressive disclosure). Advanced asks them; the summary, report and `setup_status.py` list them as pending |
| M2 | MED | Variables wording "repository and deployment variables" | Fixed: deployment-environment variables |
| M3 | MED | No git guidance; `git status` fails without `git init` | Stage 1 gives `git init` / commit and, for Bitbucket, "create the repository, push, enable Pipelines" before stage 4 |
| M4 | MED | Stale template comment after workspace substitution; `bootstrap.sh --help` was an error | Comment reworded (no placeholder text); `--help` prints usage |
| M5 | MED | Slow first validation with no progress output | The report says the first run installs tools and takes several minutes, mostly silent. Speed itself: residual |
| M6 | MED | 47-character environment names accepted; namespace truncated silently | Environment names are limited to 24 characters. The namespace is shown in the guided summary; silent truncation in the flags path is a residual |
| L1–L5 | LOW | Python README wording, 8.3 paths, guided vs non-guided doctor, GitHub workflow listed for Hybrid+Bitbucket | Hybrid labels it "GitHub workflow (Python checks)"; others residual or by design |

## Judgement

Simple Python projects: a newcomer succeeds with three answers and understands the next step.

CloudFormation/Bitbucket: before the fixes, a newcomer could reach local validation but hit five contradictions during onboarding. The contradictions found are fixed, and the most dangerous one (environments the pipeline never deploys) is now detected automatically.

## Second run (fixed version, 2026-11-19)

A new independent agent ran the same seven scenarios under the same rules. This time scenario B also asked it to configure two environments by hand (`dev`, and `prod` on `main`) by following the guide, then check consistency with the tool. Projects are under the scratchpad `uat2/`.

| Metric | First run | Second run |
| --- | --- | --- |
| Questions (A / B / C quick start, plus confirm) | 3 / 4 / 4 | 2 / 3 / 3 + confirm |
| Time to first local validation (B) | ≈6.5 min (bootstrap 391 s) | ≈5.3 min (bootstrap 262 s) |
| Documents needed (A / B) | 2 / 6 | 1 / 4–5 |
| Invalid references | Hybrid: 16 wrong paths | **0** (Hybrid paths all correct) |
| HIGH findings | 4 | 2 (both about configuring environments after generation) |
| Wrong/non-existent commands or files in guides | several contradictions | 0 missing files or commands |

The second run's findings and their resolution:

| ID | Sev. | Finding | Resolution |
| --- | --- | --- | --- |
| H1 | HIGH | Deferring AWS means editing three files by hand, although the generator writes them consistently from flags | Advanced/flags is now named as the faster route in the mode menu, the post-init report and START_HERE stage 3. A tool that configures environments after generation remains open (04) |
| H2 | HIGH | After renaming `cert` to `prod` on `main` following the guide, the sample guard in `execute-reviewed` (branch equals environment name) would always stop the pipeline; `pipeline_check` says ok | `setup_status.py` reports FAILED, with the fix, when a configured environment deploys from another branch but the pipeline keeps the sample guard and no guard for that branch, or when the manual-deploy check uses an unused branch. Verified on the tester's project: FAILED. On the flag-generated project D: CONFIGURED, since the generator overrides the guard per environment. START_HERE names the guard. Tests added |
| M1 | MED | `deploy.sh --help` is an error | Usage screen added |
| M2 | MED | Non-guided report: "Repository structure: not checked" | By design (scripted init stays fast); the command to run is printed |
| M3 | MED | Python `project.py check` before `bootstrap` fails with a uv lockfile error | Open: Python template wording (04) |
| M4 | MED | Python README addresses the tool author | Open (04) |
| M5 | MED | Hybrid keeps a GitHub workflow that also runs the infrastructure checks, labelled "Python checks" | Open: wording/labelling (04) |
| M6 | MED | Hybrid root README/AGENTS do not mention `docs/START_HERE.md` | Open (04); the post-init report names it |
| M7 | MED | Namespace may contain hyphens while AWS_SETUP recommends hyphen-free namespaces in shared accounts | Open; organisational rule from AR-CF-FINAL-003 |
| M8–M9 | MED | OIDC UUIDs hedged ("verify in the Bitbucket UI"); prerequisites spread over three guides; `aws sts get-caller-identity` in procedure step 3 while stage 4 says "AWS: none" | UUID location re-checked against Atlassian docs (UI labels can change). Step 3 is marked read-only and belongs to stage 5. Consolidation remains open |
| L1, L7, L8 | LOW | `bootstrap.sh` usage `<env>`; plain-mode empty-directory message; "workspace ID" vs "slug" | Fixed |
| L2–L6, L9 | LOW | Example uses `sandbox`; receipt FAILED after a harmless edit (accurate); `pipeline_check` vs `setup_status`; region `us-east-9` accepted | Open/accepted |

Tester's verdict: "yes with effort". A newcomer understands what, why and what comes next. Configuring environments after a quick start is the remaining error-prone part; it is now detected automatically.
