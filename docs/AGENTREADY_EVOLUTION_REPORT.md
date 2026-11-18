# AgentReady evolution report

Work item: W009. Scope: engineering standards, authoritative knowledge and portable
functional architecture reports. No consumer repositories or live AWS resources
are changed.

## Executive summary

AgentReady gains on-demand official-documentation guidance and a local functional
architecture report. CloudFormation guidance builds on the existing catalog,
lint/Guard fixtures and deployment safety boundaries. Generated projects retain
their own rendering utility after detachment.

## Initial state and implementation plan

CURRENT ARCHITECTURE: Python argparse CLI, deterministic capability services,
Copier families for Python and CloudFormation, explicit shared/project/generated
ownership, optional infrastructure composition and thin Claude adapters.

EXISTING CAPABILITIES TO REUSE: module responsibility cards; README/architecture
documents; work registry; standalone project scripts; catalog-driven CloudFormation
validation; skill synchronization; doctor and detach contracts.

MISSING CAPABILITIES: unified official-documentation policy and functional HTML
report/export. Existing CloudFormation rules needed source provenance and clearer
local/API/deployment validation boundaries.

PROPOSED FILES / MODULES: one standalone architecture-report capability and its
template views; on-demand documentation standard; targeted tests and ADR 0005.

COMPATIBILITY RISKS: older manifests, optional browser availability, source/output
ownership, Windows paths and incomplete project metadata. Preexisting local
Bitbucket pipeline modifications are retained and excluded from this task's claims.

IMPLEMENTATION ORDER: inspect and define acceptance; documentation policy;
CloudFormation guidance; report model and renderer; CLI/template integration;
targeted checks; visual/export verification; full regressions and packaging.

VALIDATION STRATEGY: fixture-driven model, escaping, deterministic output, unknown
metadata, file preservation, drift and missing optional tools; generated-family
and detach tests; representative multi-module stress scenario; actual offline AWS
fixture checks where tools are available; Ruff, format, mypy, pytest, map and build.

## Engineering improvements

The canonical standard routes material external uncertainty through suitable,
provenanced official MCP tools, official HTTP documentation, official repositories,
then clearly labeled secondary evidence. It records concise source/version/question/
conclusion evidence and explicitly handles unavailable retrieval. This is an
agent workflow, not a mandatory runtime network client or local-development gate.

CloudFormation uses its existing validation pipeline. Standards distinguish local
credential-free lint/policy checks, optional AWS API validation, reviewed change
sets and explicitly authorized deployments. Local success does not promise that
an AWS deployment will succeed. See the infrastructure engineering standard for
verified AWS links and tool limitations.

## Architecture rendering

`architecture_report.py` reads existing documentation and module declarations into
immutable provenance-bearing data. It distinguishes DECLARED, DERIVED and UNKNOWN.
Import relationships are structural observations; they do not establish functional
or production data flows. Missing information remains visible as unknown.

The self-contained HTML uses no CDN/backend. Print CSS and optional local browser
export use the same HTML. Rendering is explicit; ordinary source changes do not
trigger an expensive render. `--check` checks deterministic HTML drift.

## Model routing

The lead performs inspection, scope design, integration review and final acceptance.
Three bounded implementation tasks were delegated to `gpt-6-luna` with medium
reasoning: renderer/tests, standards/research and CLI/template integration. No
token or cost savings are measured or claimed. The running lead model was not
changed by an API call. The requested lead routing was GPT-6.1 SOL; the host's
current lead session was retained rather than claiming an unperformed model switch.
A final focused read-only review used `gpt-6.1-sol` with high reasoning. Its P2
CloudFormation resource/type association finding was reproduced, fixed with
per-resource extraction and regression tests, then re-reviewed with no further
actionable findings.

## Files changed by responsibility

- `architecture_report.py`, CLI, template source views and ownership: local report
  generation, optional export, old-project compatibility and detached usability.
- Official-documentation standards and pointers: reusable evidence workflow.
- CloudFormation engineering/skill guidance: verified references and risk-aware
  validation using existing tooling.
- Focused report/policy/integration/stress tests: functional evidence, safety,
  determinism, missing tooling and lifecycle regression coverage.
- README, architecture, ADR 0005, W009 and generated indexes/map: discoverability,
  design rationale and work tracking.
- Skill QA reference normalization: a minimal Windows 8.3 path fix found during
  the installed-wheel scenario, retaining lexical symlink/junction checks.

## Validation evidence

Final validation completed on 2026-10-22. All outcomes below were executed locally.

| Executed check | Outcome |
| --- | --- |
| `uv run ruff check .` | Passed |
| `uv run ruff format --check .` | Passed: 153 files |
| `uv run mypy src` | Passed: 30 source files |
| `uv run python scripts/generate_codebase_map.py --check` | Passed |
| `uv run pytest tests/test_architecture_report.py -q` | 10 passed, 1 skipped: real symlinks unavailable |
| Short-root and junction-boundary regressions | 3 passed; no output writes across rejected boundaries |
| `tests/test_bootstrap.py::test_opt_in_bootstrap_prepares_each_profile` | 3 passed: minimal/application/service |
| Isolated infrastructure `scripts/fixture_check.py` | Three positive and seven negative fixture cases passed |
| `uv build` | Final wheel and sdist built successfully |
| Full pytest regression, three disjoint file groups | 327 passed, 5 skipped; no failures across 332 collected cases |
| Generated-project and formal detach qualification, all three Python profiles | 6 passed in a separate final rerun |
| Installed-wheel isolated generation/doctor/render/detach/check | Python, CloudFormation and hybrid passed, including short Windows temp paths |
| `agentready render . --format pdf` and `agentready render . --check` | Passed; A4 PDF and deterministic HTML generated |

The full regression uses the unchanged pytest runner in three disjoint file groups:
sort `tests/test_*.py`, then run group slices `[0::3]`, `[1::3]`, `[2::3]` with
`UV_OFFLINE=true uv run pytest -vv --tb=short` (PowerShell sets the environment variable separately).
Final outcomes: group 1 **115 passed, 1 skipped** (18m08s); group 2 **132 passed,
2 skipped** (25m22s); group 3 **80 passed, 2 skipped** (19m58s). The five skips
require real Windows symlink creation, unavailable without the necessary privilege.
Real junction-boundary and Windows 8.3 path tests passed. The same test runner and
timeouts were retained; uv used its populated local cache to avoid PyPI DNS outages.
Logs are saved as `agentready-final-group-1.log` through `-3.log` in the local temp directory.
Earlier runs were interrupted during implementation or system suspension;
they are not counted as a successful baseline. Earlier installed-build attempts also
encountered a PyPI DNS failure. The final offline-cache rerun passed unchanged tests.
The existing generated-instruction length assertion exposed an oversized AGENTS.md;
the template was compacted to 1,895–1,950 characters across profiles, preserving
canonical links and workflow requirements. The broad regression found missing
runner help registration and generated-source trailing whitespace; both were fixed.
Installed-wheel checks exposed Windows 8.3 reference/render identity issues, covered
by an actual short-path regression. PDF checks found and corrected asynchronous
Edge completion/profile cleanup and print pagination issues.

The internal browser connection failed with an unavailable trusted native bridge,
and file-URL preview was blocked. Local Edge export succeeded; Poppler rendered
every page of the two-page module example and the repository report for inspection.
The module example's cards, explicit flow, source badges and relationship diagram
fit the A4 pages; no navigation/print controls appear in the PDF.

## Practical stress scenarios

| Scenario | Expected behavior | Actual behavior and checks | Result / limitations |
| --- | --- | --- | --- |
| A: understanding | Show declared capabilities and boundaries | Multi-module application cards and explicit architecture section appear with source provenance | Passed targeted renderer/stress tests; other document conventions remain unknown |
| B: evolution | Detect meaningful architectural drift | Changing a declared responsibility makes `--check` fail; regeneration changes the HTML | Passed; drift checking targets HTML |
| C: infrastructure | Apply existing offline validation without deployment | Isolated `prepare_tools` followed by `scripts/fixture_check.py`: three positive and seven negative fixtures passed with real lint/Guard tools | Passed; no credentials or AWS operations, no deployment guarantee |
| D: documentation uncertainty | Prefer authoritative sources and preserve unavailable status | AWS official HTTP sources were researched and recorded in the infrastructure source appendix; policy delivery/source order/unverified handling tests pass | Policy contract verified; no autonomous MCP client or model-behavior simulation is claimed |
| E: detach | Retain source, report and native regeneration | Detached multi-module stress and installed-wheel family checks exercise standalone rendering | Final family outcomes are recorded in validation evidence |
| F: repeatability | Stable output for unchanged source inputs | Repeated HTML and detached render bytes match; short and canonical Windows roots share report identity | Passed targeted regressions; PDF metadata is browser-dependent |

Fixed defects were P1 for broken runner bootstrap/format integration and P2 for
Windows aliases, asynchronous optional PDF export and print pagination. No P0
issue or cloud mutation was observed. The review also found and resolved a P2
resource/type association error when a CloudFormation `Type` line has a comment;
unsupported forms now stay unknown for that resource instead of shifting later types.

## Compatibility assessment

New capabilities are additive. Existing project commands and canonical module/work
metadata remain authoritative. Reports and standalone tooling have no AgentReady
runtime import or cloud/account requirement. Older projects do not need to adopt
the new shared files to continue ordinary development. Optional PDF tooling is
separate from HTML generation.

## Remaining risks

- Extraction follows the existing single-package/module-card conventions and
  explicitly titled functional-flow/deployment sections. It is not a semantic
  interpreter of arbitrary prose, code, or runtime traffic. The AgentReady repository
  itself has no module responsibility cards, so its report deliberately shows
  unknown responsibilities instead of inventing them.
- CloudFormation resource/reference extraction recognizes the bundled expanded
  YAML layout; it is a conservative structural view, not a full YAML/JSON/intrinsic
  evaluator or substitute for lint/Guard. Unsupported layouts can remain unknown.
- Automated PDF needs an installed Edge/Chromium browser. Existing PDF destinations
  are preserved; choose a fresh `--output` path. `--check` supports HTML only, and
  browser PDF metadata is not byte-deterministic. Temporary browser-profile cleanup
  is best effort when Windows retains file handles.
- Five tests requiring real symlink creation were skipped because Windows does not permit it;
  junction-boundary rejection and real Windows 8.3 paths have separate passing tests.
- Documentation tests validate the delivered workflow, not whether a future agent
  follows it. No new network retrieval service is introduced. Optional
  `cloudformation-validate` is documented but was not installed/executed; existing
  cfn-lint/Guard coverage was used instead.

No AWS deployment, live account validation or cloud mutation was performed. CI was
not executed remotely and remains authoritative.

## Usage guide

Read `docs/agent/standards/official-documentation.md` when external technical behavior
is uncertain. In CloudFormation projects, follow
`.agents/skills/cloudformation-change/SKILL.md` and `docs/infrastructure/ENGINEERING.md`.

```console
python scripts/project.py bootstrap
python scripts/project.py verify
agentready render .
agentready render . --check
agentready render . --format pdf
agentready render . --format pdf --output docs/generated/architecture/revision-2.pdf
python scripts/project.py render
python scripts/project.py render --check
```

The first two commands prepare and validate an infrastructure project using its
existing project-local tool workflow. They do not deploy resources. For an
individual template, use the locally available `cfn-lint path/to/template.yaml`
and `cfn-guard validate --rules policies/security.guard --data path/to/template.yaml`.
Hybrid infrastructure policy paths are under `infrastructure/policies/`.

Open `docs/generated/architecture/index.html` and select **Print or save as PDF**
for manual browser export. Regenerate with the same render command after changing
architecture sources; review the generated diff. Existing projects can use the
installed `agentready render PATH` command without adopting new files. Only newly
initialized projects ship `scripts/project.py render`; adoption/update does not
silently overwrite existing project files.

## Final verdict

**READY_WITH_LIMITATIONS**

The full 332-case regression completed with 327 passes and five environment-limited
symlink skips. Static checks and final packaging passed, all three Python profiles
passed generated-project/detachment qualification, and the final two-page A4 report
was visually inspected. HTML stays deterministic and standalone after detach.
The documented extraction conventions, optional browser requirement and absence of
live AWS/remote CI validation remain the concrete limits.
