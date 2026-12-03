# AR-UX-004 — 00 · UX improvements

## Initial assessment (current journeys run with scripted answers, before changes)

| Current behaviour | UX issue | Improvement | Priority |
| --- | --- | --- | --- |
| `--guided` rejected for Python ("require --family cloudformation") | The guided mode only exists if you already know the flags | Wizard for every project type, starting with "What do you want to create?" | HIGH |
| 4 free-text prompts (CI, workspace, region, environments), no project type or profile | No orientation; jargon (OIDC, slug) unexplained | Menus with one-line help; explanations before workspace/AWS questions | HIGH |
| Invalid answer (`europe`, `gitlab`, region without environments) aborts the whole run at the end | All answers lost; error after the fact | Each answer validated immediately and re-asked | HIGH |
| EOF / Ctrl-C raises an exception (traceback) | Unsafe cancellation | `q`, Ctrl-C or end of input prints "Cancelled: nothing was written." | HIGH |
| Non-empty target reported after all questions | Wasted effort | Pre-check before any question | MEDIUM |
| No summary or confirmation | User cannot see what will be generated | Summary (configured now / not needed / later / limitations) + Create / Change answers / Cancel | HIGH |
| Post-init: "Created project at" (Python) or a 10-step list; "Authentication: Bitbucket OIDC" | No validation result; implies OIDC is configured | Structured report: created, components, validation, pending (NOT VERIFIED / NOT READY), one next action, entry point | HIGH |
| No way to see setup progress later | Users lose track between sessions | `python scripts/setup_status.py` (offline; `--aws <env>` read-only) | MEDIUM |
| `--guided` refused without a TTY | Cannot be scripted or tested | Answers can be piped; missing input cancels | LOW |

## Changes

- **Wizard** (`src/agentready/render/wizard.py`, new):
  - progressive disclosure, Quick start / Advanced;
  - validation using the same rules as the flags;
  - summary and edit loop.
  
  Flags fix their answers; conflicting flags are refused before any question.
- **Post-init report** (`src/agentready/render/next_steps.py`, new) for every project type. `cli.py` wires both. The doctor runs only in guided or `--bootstrap` runs, so scripted init stays fast.
- **Setup status** (`templates/cloudformation/template/scripts/setup_status.py`, new):
  - items with state, evidence and next action, ending in a `NEXT:` resume point;
  - offline receipt verification;
  - pipeline-versus-environments check;
  - `--aws <env>` runs the existing read-only `bootstrap.sh status`;
  - writes nothing, persists nothing, masks account IDs.
- **Documentation** (see 02):
  - START_HERE: "Where am I?", stage table with AWS impact, two-level map, Hybrid paths by templating, git and Bitbucket-repository steps, environment and branch rules.
  - OIDC procedure table (11 steps).
  - Corrected stale log messages.
  - Hybrid infrastructure guides and README.
  - `bootstrap.sh --help`.
- **Messages:**
  - Environment errors explain the rule (`dev,prod=main`); names are limited to 24 characters.
  - `--environments` help shows the syntax.
  - The non-empty-target error suggests the fix.
- **Removed:** the old `guided_options` and `ci_provider.summary`.
- **Tests (new):**
  - `tests/test_wizard.py`: 19 unit tests, no rendering.
  - `tests/test_docs_contract.py`: 12, no rendering.
  - `tests/test_setup_status.py`: 11.
  - `tests/test_guided_init.py`: guided and report sections rewritten.
  - The FOCUSED mapping in `scripts/test_tiers.py` was extended.

## Results

See 03 (acceptance) and 04 (tests and status). In short:
- Python creation takes 3 answers.
- CloudFormation quick start takes 4.
- Cancelling never writes.
- The report never claims an external service works.
- The independent review raised 0 CRITICAL / 0 HIGH findings.
- The acceptance test's 4 HIGH findings are fixed.
