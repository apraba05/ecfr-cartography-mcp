# eCFR Cartography — Product and Design System V2

## Product requirements

eCFR Cartography is a regulatory intelligence instrument for engineers, legal operations teams, compliance analysts, and AI agents. It converts the live Code of Federal Regulations into a navigable citation graph so a user can identify structural hubs, isolated sections, and candidate stale references without reading a part linearly.

The public experience must accomplish three jobs:

1. Explain the product and its proof point in under thirty seconds.
2. Let a visitor directly explore a real 45 CFR Part 170 graph.
3. Make the MCP integration credible enough for an engineer to install immediately.

The redesign preserves all six existing tools and the D3 graph while adding a first-class section search, persistent section inspector, relationship highlighting, keyboard controls, responsive behavior, and accessible controls.

## User personas

- **AI platform engineer:** evaluates MCP tools for grounded regulatory research and wants clear API boundaries, installation details, and honest limitations.
- **Compliance analyst:** needs to find what a section depends on, what cites it, and whether a reference may be stale.
- **Technical founder or investor:** wants a legible product thesis, differentiated demo, and evidence that the graph is built from real production data.
- **Open-source contributor:** needs to understand the architecture, run the tests, and locate extension points quickly.

## UX flow

1. Land on the product brief and understand the core claim: regulations are a graph, not a document.
2. Read the evidence ledger: 51 sections, 63 references, two structural hubs, one stale candidate.
3. Enter the live graph from the hero or primary action.
4. Search for a section, inspect its incoming and outgoing relationships, and isolate its neighborhood.
5. Open the flagged § 170.503 reference to understand why it matters.
6. Return to the brief, review the six MCP tools, and copy the installation or configuration snippet.

## Edge cases

- D3 or its CDN fails: the graph shows an explicit loading/error state rather than an empty canvas.
- A search has no matches: the UI reports no result and leaves the graph usable.
- A referenced target is absent: it is materialized as a dashed ghost node and clearly labeled a candidate, not a legal conclusion.
- A section has no relationships: it remains searchable and is described as an orphan.
- Small screens: the inspector becomes a bottom sheet and controls remain reachable without obscuring the graph.
- Reduced motion: transitions and animated emphasis are removed.
- Keyboard-only use: `/` focuses search, `Escape` clears selection, `R` resets the view, and graph controls expose visible focus states.

## Information architecture

### Product brief

- Global masthead
- Product thesis and primary actions
- Evidence ledger
- Interactive graph preview
- Findings / regulatory defect narrative
- Six-tool capability ledger
- Install and MCP configuration
- Three-minute investigation sequence
- Product principles and provenance
- Footer

### Graph workspace

- Compact masthead and navigation
- Search and view controls
- Legend and live graph canvas
- Section inspector with incoming/outgoing references
- Loading, no-result, and dependency-error states

## Component architecture

The deployment remains intentionally static and framework-free. Components are semantic HTML regions with a small shared visual vocabulary:

- `Masthead`
- `HeroBrief`
- `EvidenceLedger`
- `GraphPreview`
- `FindingCard`
- `ToolLedger`
- `CodePanel`
- `InvestigationTimeline`
- `GraphToolbar`
- `GraphCanvas`
- `SectionInspector`
- `Toast` / `StatusMessage`

The graph script separates data normalization, rendering, selection state, search, zoom, and responsive layout so it can later move into a typed client without changing behavior.

## Backend architecture

The existing Python architecture remains the source of truth:

- eCFR API client fetches title/part XML and version metadata.
- Pure citation extractor converts text references into normalized edges.
- `ReferenceGraph` computes in-degree, hubs, orphans, and dangling references.
- FastMCP server exposes six JSON-returning tools over stdio.
- Visualizer serializes the exact graph representation used by the MCP tools into a static D3 document.

No new backend is required for the marketing and graph experience. This keeps the demo deterministic and inexpensive while retaining a direct path to live multi-part exploration.

## API design

The public MCP contract remains:

- `search_regulations(query, per_page)`
- `get_part_structure(title, part)`
- `get_section_text(title, part, section, date?)`
- `map_part_references(title, part)`
- `find_stale_references(title, part)`
- `get_section_history(title, part, section)`

Every tool returns structured JSON and serializes errors as `{ "error": string }`. A future HTTP transport should mirror these inputs and return the same domain objects, preserving MCP as an adapter rather than the core.

## Database schema

The current system intentionally has no database; the authoritative source is the live eCFR API and the process cache is ephemeral. A future persistence layer would use:

- `regulation_snapshots(id, title, part, effective_date, fetched_at, source_hash)`
- `sections(id, snapshot_id, identifier, heading, text_hash)`
- `citations(id, snapshot_id, source_section_id, target_identifier, target_section_id, kind, raw_text)`
- `amendments(id, section_identifier, effective_date, removed, federal_register_url)`
- `saved_investigations(id, user_id, name, title, part, filters, created_at)`

## Folder structure

```text
server.py                 FastMCP adapter and eCFR client
citations.py              Pure citation extraction and graph domain model
visualize.py              Static graph document generator
web/
  index.html              Product brief
  graph.html              Versioned demo graph
  fonts/                  Self-hosted interface fonts
docs/
  DESIGN_SYSTEM_V2.md     Product and visual specification
tests/                    Offline domain and live integration tests
```

## Visual language

- **Canvas:** warm limestone `#f1efe7`
- **Paper:** soft ivory `#f8f6ef`
- **Ink:** near-black brown `#1f1d18`
- **Muted ink:** `#6f6a5e`
- **Rule:** `#d8d2c4`
- **Regulatory red:** `#a33b2b`
- **Federal blue:** `#315b68`
- **Orphan ochre:** `#b7742f`

Newsreader carries editorial headlines, Manrope carries interface copy, and IBM Plex Mono carries regulation identifiers and code. Motion is functional: graph re-centering, selection emphasis, panel transitions, and button feedback only.

## Roadmap

1. Ship redesigned product brief and 45 CFR Part 170 workspace.
2. Generate the graph document from the same template in `visualize.py` to prevent drift.
3. Add live title/part selection with a serverless cache.
4. Add point-in-time graph comparison and amendment overlays.
5. Add authenticated saved investigations and shareable findings.

## Future features

- Statute-to-regulation authorization graph
- Point-in-time graph diffing
- Federal Register amendment provenance
- Multi-part dependency exploration
- Natural-language investigation copilot
- Team annotations and review workflows
- Exportable evidence packets with source citations
- Change alerts for watched regulatory neighborhoods
