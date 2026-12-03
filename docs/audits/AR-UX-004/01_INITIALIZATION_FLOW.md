# AR-UX-004 — 01 · Initialization flow

## Flow

```
WELCOME ─ target pre-check (name, empty directory) ─ fails here, before any question
   │
PROJECT TYPE      1 Python application · 2 AWS CloudFormation · 3 Python + AWS (Hybrid)
   │              (skipped when --family/--with is given; only 2–3 offered when an AWS/CI flag is given)
PROJECT NAME      shown (directory name) and validated; namespace shown for AWS projects
   │
QUICK START / ADVANCED
   │
PROFILE-SPECIFIC  Quick start, Python ........ nothing
   │              Quick start, AWS ........... CI provider
   │              Advanced, Python ........... structure (minimal/application/service), preparation
   │              Advanced, AWS/Hybrid ....... (structure), CI provider, Bitbucket workspace*,
   │                                           AWS environments now? → region, environments; preparation
SUMMARY           configured now · not needed · to complete later · limitations
   │              → Create · Change answers (all questions again, previous answers as defaults) · Cancel
GENERATION
   │
VALIDATION        agentready doctor (structure), or the full local validation when "prepare now" was chosen
   │
NEXT STEPS        PROJECT CREATED · GENERATED COMPONENTS · VALIDATION RESULTS · PENDING CONFIGURATION ·
                  NEXT RECOMMENDED ACTION · DOCUMENTATION ENTRYPOINT
```
`*` only for Bitbucket.

## Question rules

- Each question is a numbered menu (number or value; Enter accepts the marked default) or a short text field with an example and its help printed above it.
- Invalid input is explained and asked again. The validators are the same as for the flags (`options.validate_workspace`, `validate_region`, `parse_environments`, `namespace_for`), so wizard and flags cannot drift.
- `q` at any prompt, Ctrl-C, end of input or an unavailable stdin means **Cancelled: nothing was written** (exit 1). The pre-check guarantees the target is untouched.
- Navigation uses the summary loop ("Change answers" re-asks everything with the current answers as defaults). There is no per-question back key: one level of navigation keeps the prompt grammar simple and was enough in the acceptance tests.
- Questions that do not apply are never asked: no AWS or CI question for a Python application, no Bitbucket question for GitHub or none, no region without environments (they are asked together after one yes/no).

## Counts (measured with scripted answers, `scratchpad/ux/audit_after.py`)

| Journey | Questions before | Questions now |
| --- | --- | --- |
| Python application | `--guided` refused for Python | 3 (type, mode, confirm) |
| CloudFormation, quick start | 3 or 4 (Bitbucket) | 4 (type, mode, CI, confirm) |
| CloudFormation + Bitbucket, advanced, AWS later | 4 | 7 |
| Hybrid, quick start | 3 | 4 |

The extra questions are the project type, the mode and the confirmation. In exchange the user gets a summary, a project-type choice and safe cancellation.

## Behaviour preserved

- Without `--guided`, `init` asks nothing. Flags, defaults and validation errors are unchanged, so scripts and CI keep working.
- `--family` now defaults to `None` internally and resolves to `python` exactly as before.
- Non-interactive output is the new structured report. It does not run the doctor, which keeps scripted init fast, and says so: "Repository structure: not checked (agentready doctor <path>)". The first line `Created project at <path>` is kept for scripts.
- `--guided` no longer requires a TTY. Answers can be piped, and missing input cancels cleanly instead of hanging or raising. This is what made the scripted acceptance tests possible.

## Decisions

- No new dependency: plain `input`/`print`, with injectable `ask`/`say` for tests.
- The wizard never writes files. `cli` applies the plan through the same `generate_project` call as the flags.
- Quick start for AWS asks only the CI provider, because it decides which files exist. Everything external is deferred and listed as pending.
- "Prepare now" (`--bootstrap`) is offered only in Advanced: it downloads tools and takes minutes.
- Removed: `options.guided_options` (the old 4-question flow) and `ci_provider.summary` (replaced by `render/next_steps.report`).
