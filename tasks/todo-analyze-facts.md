# Analyze V1 Task List — `analyze-facts`

Plan: `tasks/plan-analyze-facts.md`
Spec: `spec/SPEC-analyze-facts.md` (approved)

## Phase 1: Contract and failing tests

- [x] Task 1: Test one-to-one pairing, provenance, order, and failed input retention.
  - Acceptance: One result per input, ordered; exact page/source/Fetch data preserved; failed, missing, unreadable, or upstream-error pages retained without fabricated candidates.
  - Verify: focused offline tests fail before implementation.

- [x] Task 2: Test candidate categories, source spans, context bound, and ambiguity.
  - Acceptance: Tests cover numeric/date-time/price/quantity/quote candidates, repeats, raw span/context, heading association, bounded long-quote excerpts, and no full-text output; ambiguous numbers are not guessed into categories.
  - Verify: focused offline tests fail before implementation.

## Phase 2: Dependency-free extraction

- [x] Task 3: Implement immutable records and local HTML visible-text extraction.
  - Acceptance: Preserve provenance/order; exclude script/style; retain page-local errors and section/order references where available.
  - Verify: focused suite passes; no complete body text in output.

- [x] Task 4: Add conservative explicit-span candidate detection.
  - Acceptance: Deterministic raw candidates only; no value normalization, truth checks, generic claim inference, network, or external dependencies; document date/time coverage limitations.
  - Verify: all category/ambiguity/context tests pass.

### Phase 2: Locale-aware date spans

- [x] Task 5: Integrate Dateparser 1.5.1 using detected page language and fixed parsing settings.
  - Acceptance: Emit only bounded raw source spans, retain explicit unsupported-language status, and never serialize parsed datetime values.

## Phase 3: Integration and verification

- [x] Task 6: Verify batch isolation, section references, and source immutability.
  - Verify: hash source artifacts before/after; offline fixture tests.

- [x] Task 7: Final focused/full verification and module documentation.
  - Verify: `uv run pytest tests/test_analyze_facts.py -q`, `uv run pytest -q`, `uv run python -m compileall -q src/bref`, `git diff --check`.

### Checkpoint: `analyze-facts` complete

- [x] Tests pass without network/browser/AI.
- [x] Page provenance and raw bounded evidence are preserved; no source inputs changed.
- [x] Dateparser, Lingua, and Simplemma choices are recorded in the review and pinned in project metadata; the user authorized proceeding without another approval request.
