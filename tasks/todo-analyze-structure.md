# Analyze V1 Task List — `analyze-structure`

Plan: `tasks/plan-analyze-structure.md`
Spec: `spec/SPEC-analyze-structure.md`

This is a separate task list so the active `tasks/plan.md` and `tasks/todo.md` remain intact.

## Phase 0: Contract and dependency gates

- [x] Task 1: Resolve the open output-contract questions in the spec.
  - Acceptance: Heading/section model, structured-data formats, observed block types, and control-label rules are explicit in the spec.
  - Gate: Complete and review the existing library-evidence Tasks 1–8 before selecting a third-party parser/structured-data dependency. No new dependency is added; the Python 3.12 standard-library `html.parser` API was checked against official docs. Obtain human approval for material spec/API changes.
  - Verify: Spec has no implementation-blocking open questions; every selected dependency has reviewed official documentation and human approval.

## Phase 1: Core structural records

- [x] Task 2: Add tests and immutable page/heading records.
  - Acceptance: One output per input, same order, exact page identity/source provenance/status/errors; document title/language and headings preserved per the approved contract.
  - Verify: `uv run pytest tests/test_analyze_structure.py -q` demonstrates the required behavior; no network/browser.

- [x] Task 3: Extract links and observable controls.
  - Acceptance: Raw hrefs and visible text preserve source order; approved controls and available label evidence are represented; no link is followed and no script runs.
  - Verify: Focused tests cover populated and absent optional attributes.

- [x] Task 4: Extract the approved structured-data formats.
  - Acceptance: Supported formats parse locally; malformed data is page-local and does not discard other records.
  - Verify: Offline fixtures cover each selected format and malformed input.

- [x] Task 5: Extract the approved section/content-format observations.
  - Acceptance: Only the agreed normalized features are emitted; no full DOM or general body-text dump.
  - Verify: Fixtures assert exact order and counts/locations required by the approved spec.

## Phase 2: Integration and verification

- [x] Task 6: Run the module on the existing `gry-casino` Fetch data.
  - Acceptance: 23 records remain represented; 22 successful HTML files can be parsed; the failed Fetch record and all original ranks/provenance remain intact.
  - Verify: Compare SERP/Fetch/HTML input hashes before and after; use no network or browser.

- [x] Task 7: Final verification and stable contract documentation.
  - Acceptance: Focused and full suites pass, docs match the implemented module, and no upstream artifact is modified.
  - Verify: `uv run pytest tests/test_analyze_structure.py -q`, `uv run pytest -q`, `uv run python -m compileall -q src/bref`, and `git diff --check`.

### Checkpoint: `analyze-structure`

- [x] Every page and provenance link survives in order.
- [x] Module tests and full suite pass without external services.
- [x] Existing SERP, Fetch, and HTML files remain unchanged.
- [x] No dependency was added; any future dependency remains gated on evidence review and approval.
- [x] Human reviews the completed module before work moves to the next capability.
