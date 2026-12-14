# Implementation Plan: Analyze V1 — `analyze-structure`

Source spec: `spec/SPEC-analyze-structure.md`
Capability order: `analyze-ingest` → `analyze-structure` → `analyze-language` → `analyze-facts` → `analyze-corpus` → `analyze-export` → `analyze`.

## Scope

Implement only the approved `analyze-structure` module. Analyze V1 remains one release. This plan does not implement language analysis, fact extraction, corpus comparisons, export, or the Analyze CLI orchestrator.

The existing `tasks/plan.md` and `tasks/todo.md` are still active and contain library-review work. They are intentionally left untouched. Their Tasks 1–8 and human review of the resulting evidence are prerequisites before selecting or adding a third-party parser/structured-data dependency. This plan does not duplicate or close those tasks.

## Overview

Consume `IngestedPage` records and return one immutable, normalized structure record for each input page, preserving order and provenance. Extract only the agreed structural observations; do not emit a full DOM or general body-text copy. Work stays offline and leaves source inputs unchanged.

## Architecture Decisions and Gates

- Reuse `IngestedPage` and `SerpSource`; do not change the `analyze-ingest` input contract.
- Preserve every input page, including failed Fetch and upstream ingestion-error records.
- Do not select or add a third-party dependency until the existing library-review tasks are complete and their recommendations are human-reviewed.
- The output contract has been resolved in the approved spec; preserve it unless the human approves a material change.
- Module outputs stay in memory; `analyze-export` owns persisted artifacts under `reports/<query>/analysis/`.
- Each implementation task is test-first and leaves the full existing test suite runnable.

## Task List

### Phase 0: Contract and dependency gates

- [x] Task 1: Close the structure-output contract in the approved spec
  - Resolve heading/section representation, supported structured-data formats, block observations, and control-label rules.
  - Record the final choices in `spec/SPEC-analyze-structure.md`; if choices materially change the approved scope, obtain human approval before implementation.
  - Dependency: existing library-review Tasks 1–8 and human review are required before selecting a third-party parser/structured-data dependency. The Python 3.12 standard-library `html.parser` API was checked against official docs; no new dependency is added.

### Phase 1: Core structural records

- [x] Task 2: Add tests and immutable result types for page metadata and headings
  - Preserve page identity, all SERP sources, Fetch status, and upstream errors.
  - Cover title/language, document-order headings, hierarchy/level edge cases, empty HTML, and one result per input.

- [x] Task 3: Extract links and observable controls
  - Cover source order, raw `href`, visible text, forms, buttons, inputs, selects, textareas, and missing attributes according to the finalized spec.
  - Assert that no link or external resource is requested and no page script is executed.

- [x] Task 4: Extract the approved structured-data formats
  - Add tests for each format chosen in Task 1, plus malformed data and page-local error behavior.
  - Use the reviewed dependency only if approved; otherwise use the smallest documented standard-library/existing-dependency path that meets the contract.

- [x] Task 5: Extract the approved section/content-format observations
  - Add tests for the exact block/section taxonomy agreed in Task 1 and preserve document order where specified.
  - Do not emit full DOM or general body text.

### Phase 2: Integration and verification

- [x] Task 6: Verify batch isolation and existing-data compatibility
  - Process all records from `reports/gry-casino/fetch.json` using the already-present `data/html/` files.
  - Confirm all 23 pages remain represented, the 22 successful pages are available for parsing, the failed page remains preserved, source ranks are unchanged, and input-file hashes do not change.

- [x] Task 7: Run focused and full verification; document the module contract
  - Run the focused module tests, full pytest suite, compile check, and diff check.
  - Document only the stable public behavior; leave final artifact writing to `analyze-export`.

### Checkpoint: Core module

- [x] All pages and provenance survive extraction in the original order.
- [x] Focused and full test suites pass without network/browser/model calls.
- [x] Existing SERP, Fetch, and HTML files remain byte-for-byte unchanged.
- [x] No parser dependency was added; the standard-library parser was verified against Python 3.12 docs.
- [x] Human reviews the completed module before planning the next capability.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| HTML parser has limited tree-repair behavior | Medium | Cover representative malformed markup with offline fixtures and keep page provenance on parse errors. |
| Parser choice adds an unreviewed dependency or local model | High | Keep dependency selection gated on the active library-review plan and human review. |
| Malformed HTML/structured data drops an entire page | Medium | Keep one output per input and record page-local extraction errors. |
| Link extraction accidentally becomes crawling | High | Preserve raw `href` only; no network calls or destination resolution. |
| Structure output grows into raw DOM/content copying | Medium | Enforce the normalized-output boundary with tests. |

## Open Questions / Blocking Inputs

- Tasks 1–8 and the library-evidence checkpoint in `tasks/plan.md` remain incomplete. No new dependency may be selected until they are complete and reviewed.
- The approved output details are recorded in `spec/SPEC-analyze-structure.md`.
