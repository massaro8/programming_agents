# Portable functional architecture reports

Status: Accepted

## Context

AgentReady already ships independent repository utilities and canonical Markdown
architecture/module knowledge. Users need a readable functional report without a
runtime framework, a second registry, network access, or an AgentReady installation.

## Decision

Extract a small, provenance-bearing architecture model from existing documents and
module declarations. Render deterministic self-contained HTML with inline diagrams
and print styles. Explicitly mark missing information rather than infer business
flows from imports or directory names. Browser printing and optional local headless
browser export consume that same HTML.

Ship the implementation as a standalone project utility as well as an AgentReady
CLI capability. Rendering and drift checking are explicit operations, outside the
default synchronization loop. Protect handwritten outputs. Keep new shared
artifacts optional for older Python manifests; detachment preserves utilities and
reports. No new production dependency is required.

Engineering guidance remains on demand: uncertainty about external technology
routes to the official-documentation standard, and AWS-specific lifecycle and
validation rules remain scoped to infrastructure projects.

## Consequences

Reports can be regenerated after detachment and opened offline. Extraction is
deliberately conservative: undocumented flows, integrations and responsibilities
remain unknown. Automatic PDF export depends on an available local browser;
HTML generation and manual print-to-PDF do not require that optional integration.
