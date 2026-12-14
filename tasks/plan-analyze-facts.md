# Implementation Plan: Analyze V1 — `analyze-facts`

Source spec: `spec/SPEC-analyze-facts.md` (approved)
Capability order: `analyze-structure` → `analyze-language` → `analyze-facts` → `analyze-corpus`.

## Scope

Implement source-linked, deterministic fact **candidates** from local page HTML. Preserve exact candidate text and bounded context (maximum 240 Unicode code points), ordering, section association where available, and all page provenance. Do not validate claims, normalize values, or emit complete body text.

Surface patterns use the Python standard library. Locale-aware date spans use reviewed Dateparser 1.5.1 with the page language from `analyze-language`; parsed datetime values are discarded. The user's direct instruction authorizes this dependency without another approval checkpoint.

## Architecture Decisions

- Pair `IngestedPage` with `StructurePage` by exact `page_id`; keep one result per input and preserve order/provenance.
- Extract visible text from the in-memory HTML; exclude script/style content. Do not modify source records/artifacts or emit full extracted text.
- Preserve occurrences in document order; do not deduplicate spans.
- Use evidence categories from the approved spec: numeric expression, date/time expression, price/currency, quantity/unit, and quote. If a number has no explicit currency/unit evidence, keep it as a numeric candidate rather than infer a meaning.
- Keep source spans/context raw. No conversion to canonical date/currency/unit, no validation, and no inferred missing fields.
- Use standard-library `HTMLParser` and conservative patterns for explicit spans; use Dateparser only for locale-aware date/time span discovery with fixed `RELATIVE_BASE`. Preserve raw source substrings and explicit unsupported-language status.
- No CLI, export, persistence, network, browser, model, or LLM work in this module.

## Task List

### Phase 1: Contract and failing tests

- [x] Task 1: Add failing tests for page pairing, provenance, order, and failed inputs.
  - Acceptance: One result per input in order; exact identity/source/Fetch provenance survives; failed Fetch, upstream errors, missing HTML, and unreadable HTML remain represented without candidates.
  - Verify: `uv run pytest tests/test_analyze_facts.py -q` fails for absent behavior; fixtures are local and source files remain unchanged.
  - Dependencies: none.
  - Files: `tests/test_analyze_facts.py`.

- [x] Task 2: Add failing tests for candidate evidence and bounded context.
  - Acceptance: Fixtures exercise each approved candidate category, repeated occurrences, ambiguous values, raw span preservation, 240-code-point text/context bounds (long quote excerpts flagged), document order, and no full-text/HTML output. Ambiguous values remain raw and are not overclassified.
  - Verify: focused tests fail before implementation and use offline fixtures only.
  - Dependencies: Task 1.
  - Files: `tests/test_analyze_facts.py`.

### Phase 2: Dependency-free extraction slice

- [x] Task 3: Implement immutable result/candidate records and local visible-text extraction.
  - Acceptance: Pair input by `page_id`; retain one output per page; parse local HTML with the standard library, omit script/style text, associate heading section/order when recoverable, and isolate page-local errors.
  - Verify: Tasks 1–2 pass; result records contain only bounded evidence and never the complete body text.
  - Dependencies: Tasks 1–2.
  - Files: `src/bref/analyze/facts.py`, `tests/test_analyze_facts.py`.

- [x] Task 4: Implement conservative candidate detection for explicit numeric, date/time, price/currency, quantity/unit, and quotation evidence.
  - Acceptance: Emit exact spans or marked 240-code-point quote excerpts in deterministic order; preserve ambiguity; do not convert values or treat general unquoted propositions as facts. Document date/time pattern coverage and mark unsupported/unavailable behavior rather than claiming broad language support.
  - Verify: focused category tests pass, including ambiguous date and unit/currency examples; no external service or dependency is used.
  - Dependencies: Task 3.
  - Files: `src/bref/analyze/facts.py`, `tests/test_analyze_facts.py`.

### Phase 2: Locale-aware date spans

- [x] Task 5: Use reviewed Dateparser for locale-specific date/time span candidates.
  - Acceptance: Run `search_dates()` with detected page language, strict parsing, and a fixed relative base; emit only original text spans, never parsed/normalized values.
  - Verify: French month-name dates, unsupported-language status, existing raw ambiguous numeric behavior, and no input mutation.
  - Dependencies: `analyze-language` output; Dateparser 1.5.1.
  - Files: `pyproject.toml`, `uv.lock`, facts module/tests/spec.

### Phase 3: Integration and verification

- [x] Task 6: Verify batch isolation, section references, and immutability.
  - Acceptance: Successful and failed pages remain represented; candidates retain source section/order where available; source HTML/manifest are byte-for-byte unchanged.
  - Verify: hash inputs before/after; tests remain offline and deterministic.
  - Dependencies: Tasks 3–4.
  - Files: `tests/test_analyze_facts.py` and module docs if needed.

- [x] Task 7: Run focused/full checks and document stable module behavior.
  - Acceptance: Implementation matches the approved spec, including explicit date-coverage limits and no truth verification/normalization.
  - Verify: `uv run pytest tests/test_analyze_facts.py -q`, `uv run pytest -q`, `uv run python -m compileall -q src/bref`, `git diff --check`.
  - Dependencies: Task 6 (and Task 5 only if approved dependency work changes behavior).
  - Files: `src/bref/analyze/facts.py`, `tests/test_analyze_facts.py`, relevant docs.

### Checkpoint: Dependency-free slice

- [x] Focused and full test suites pass without network/browser/AI.
- [x] All outputs preserve exact provenance and bounded raw evidence.
- [x] No source artifact changes; Dateparser is pinned and used locally without runtime downloads.
- [x] The user's direct instruction authorizes completing the module without another review checkpoint.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Ambiguous numbers get mislabeled as prices, dates, or measurements | High | Require explicit surface evidence; otherwise emit a generic numeric candidate; never normalize. |
| Locale-aware date search includes adjacent words or misses forms | Medium | Preserve the exact returned substring, keep it as an unverified candidate, use explicit statuses, and retain conservative patterns as fallback. |
| Context excerpts accidentally leak the whole page | Medium | Bound context to 240 Unicode code points and test upper bound/no body-text field. |
| HTML/section parsing loses source order or section relation | Medium | Use offline malformed/multi-section fixtures; preserve order and allow null section association when uncertain. |
| Heuristics are mistaken for verified facts | High | Name records candidates, retain raw evidence/method, and exclude verification/normalization from this module. |

## Open Questions

- The V1 spec excludes generic unquoted factual claims; they require semantic interpretation and are not part of this module.
- Dateparser is used only for raw locale-aware date spans; generic unquoted claims remain excluded because they require semantic inference.
