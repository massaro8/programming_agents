# W009 — Engineering standards and architecture reports

Type: FEATURE
Status: DONE
Verification evidence: REQUIRED

## Normative specification

### Objective
Deliver official documentation guidance, conditional AWS engineering standards, and portable functional architecture HTML/PDF.

### Context
User-authorized AGENTREADY-EVOLUTION implementation; preserve existing local Bitbucket changes.

### Functional requirements
- Reuse canonical docs and module cards, distinguish declared/derived/unknown evidence.
- Offline deterministic HTML, print PDF, optional automated PDF and explicit drift checking.
- Deliver standards and standalone tooling in generated projects without runtime imports.

### Inputs / outputs
Canonical local docs/cards/catalog -> provenance model -> HTML and optional PDF; explicit CLI and standalone project runner.

### Constraints
- No cloud deployments, new mandatory dependencies, or silent user-file overwrites.

### Non-goals
- Remote retrieval service, plugin framework, and consumer project modifications.

### Acceptance criteria
- Targeted regression, full baseline checks, package build and isolated detach/render tests pass.

### Manual validation
Inspect generated HTML and optional PDF when local tooling is available.

## Documentation impact

README: UPDATED
ARCHITECTURE: UPDATED
ADR: CREATED docs/adr/0005-portable-architecture-reports.md
OTHER: UPDATED

## Changelog

Summary: Official-source engineering guidance and portable functional architecture HTML/PDF.
User impact: USER_VISIBLE
Breaking: NO
Migration: NOT_REQUIRED

## Implementation record

### Result
COMPLETE

### Files changed
Standalone architecture model/renderer, CLI and templates, additive ownership, policy/CloudFormation guidance, targeted integration/stress tests, architecture/product docs, report and generated artifacts.

### Dependencies added/changed
None. Optional PDF uses an installed Edge/Chromium browser; infrastructure checks reuse existing project-local tooling.

### Verification performed
Full regression: 327 passed, 5 Windows symlink skips across three disjoint pytest groups. Separate generated-project/detach qualification: all 6 cases passed. Ruff, format, mypy and final wheel/sdist build passed. Real lint/Guard fixtures, installed-wheel lifecycle, standalone render and two-page PDF visual checks passed. Final verification receipt: docs/verification/W009.json. See docs/AGENTREADY_EVOLUTION_REPORT.md for commands and limits.

### Design decisions
One stdlib source copied into generated projects; existing metadata is authoritative; HTML shares its print representation with optional PDF; drift checks are explicit; AWS sources remain infrastructure-scoped.

### Deviations or blockers
Internal browser bridge unavailable and file URL preview blocked; visual verification uses locally generated PDF pages. No live AWS operations. Full pytest used three disjoint file groups with the existing runner/timeouts and populated offline uv cache after system suspension and PyPI DNS failures. Five real symlink cases are skipped due to Windows privilege; junction and 8.3 path cases passed.

### Follow-up candidates
Broader document conventions and optional richer diagram layouts can be added against real project needs.

### AgentReady observations
Regression found runner help registration and generated-source trailing whitespace defects; installed-wheel stress exposed Windows 8.3 skill-reference normalization. Minimal fixes and regressions preserve existing boundaries.
