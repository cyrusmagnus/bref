# Implementation Plan: Analyze V1 — `analyze-language`

Source spec: `spec/SPEC-analyze-language.md` (human-approved)
Capability order: `analyze-ingest` → `analyze-structure` → `analyze-language` → `analyze-facts` → `analyze-corpus` → `analyze-export` → `analyze`.

## Scope

Implement only the approved `analyze-language` capability. Analyze V1 remains one release. Preserve `tasks/plan.md` and `tasks/todo.md`; they already contain active shared library-review work. Use this module-specific plan, following the established `analyze-structure` plan convention.

The reviewed documentation justified Lingua 2.2.0 for local language identification and Simplemma 2.0.0 for tokenization/lemmatization. The user explicitly directed implementation to proceed without further approval. Runtime analysis stays local; the packages and models are installed with the Python environment, not downloaded by the CLI.

## Architecture Decisions

- Consume matching `IngestedPage` and `StructurePage` records by `page_id`; retain one output per page in input order.
- Read text from the original in-memory HTML locally because `StructurePage` intentionally does not carry body text. Do not write, alter, or include complete body text in output.
- Use the page's declared/detected language when reliably available; never replace it with a query language. Keep query language only as source provenance. If identification fails, represent it as undetermined.
- Preserve a recognized page language when a specific operation is unsupported; represent operation availability separately from language identity.
- Begin with dependency-free text/paragraph measurement and exact surface-form query matches (Unicode casefold plus collapsed whitespace; at most five contexts per source query, each at most 160 characters). Preserve an HTML-declared language as a declaration; when it is absent, mark language undetermined without falling back to query language. This is not content-based detection. Add content-based detection, tokenization, lemmatization, and language-aware matching only after the shared library evidence is reviewed and approved.
- All behavior is local, deterministic, page-isolated, and covered by offline tests. Do not modify upstream SERP, Fetch, or HTML artifacts.

## Task List

### Phase 1: Dependency-free analysis foundation

- [x] Task 1: Add failing tests for page pairing, provenance, and failure retention
  - Cover exact `page_id` pairing, input order, multiple source/query languages, failed Fetch records, unreadable/missing HTML, and no fabricated metrics.
  - Verify: focused tests fail for missing behavior before implementation and use temporary/local inputs only.
  - Dependencies: none.

- [x] Task 2: Extract visible text, basic metrics, and exact surface-form query matches
  - Add immutable result/metric records and standard-library HTML text extraction; exclude script/style data; keep body text internal and output only counts/statuses/match evidence.
  - Compute deterministic character and paragraph counts at page/section level using document-order heading indices consistent with `StructurePage`; retain any HTML-declared language distinctly from query-language provenance.
  - Match each source query with Unicode casefolding and collapsed whitespace only; report per-source counts, section order, and bounded contexts. Do not stem, lemmatize, translate, or use semantic expansion in this dependency-free slice.
  - Verify: focused tests cover Unicode, malformed/unclosed HTML, section order, script/style exclusion, multiple source queries, repeated occurrences, bounded contexts, no body-text output, and unchanged inputs.
  - Dependencies: Task 1.

### Dependency decision: complete

- [x] Task 3: Review candidates and select the minimal dependency pair
  - Lingua 2.2.0 detects among 75 languages locally; its packaged model footprint is about 162 MB.
  - Simplemma 2.0.0 supplies the script-aware tokenizer and bundled lemmatization dictionaries; unsupported languages retain the detected code and explicit unsupported statuses.
  - The user's direct instruction authorizes implementing the decision without another checkpoint. Dependency review evidence: `docs/analyze-library-review.md`.

### Phase 2: Language-aware processing

- [x] Task 4: Add failing tests for page-language precedence and undetermined status
  - Test detected page language taking precedence over each source query language and no query-language fallback when detection fails.
  - Verify: offline tests fail before implementation; include detected-but-operation-unsupported behavior.
  - Dependencies: Task 3.

- [x] Task 5: Implement local page-language identification
  - Use only the human-approved, documented implementation; content-based detection may supplement/override a declaration only according to the reviewed tool behavior. Keep the method/status explicit and preserve page/source provenance.
  - Verify: tests cover multilingual, short, mixed-script, declared-language, and undetermined cases within documented tool limits.
  - Dependencies: Task 4.

- [x] Task 6: Add tests and implement tokenization, original-form counts, supported lemmas/n-grams, and operation statuses
  - Keep unsupported operations explicit; never fabricate zero values or silently substitute another language.
  - Verify: deterministic fixtures cover Unicode normalization, token/form counts, and supported/unsupported behavior.
  - Dependencies: Task 5.

- [x] Task 7: Add language-aware query normalization where reviewed tooling supports it
  - Preserve Task 2's exact surface-form result; add supported token/lemma matching without translation or semantic expansion and retain page/section references and bounded snippets.
  - Verify: cover multiple queries/sources, language mismatch, no-match, repeated matches, and explicit unsupported-operation behavior.
  - Dependencies: Task 6.

### Phase 3: Integration and verification

- [x] Task 8: Verify batch isolation and existing-data compatibility
  - Process local Fetch/HTML fixtures and retain failed/unreadable records without changing upstream files.
  - Verify: compare source hashes before/after; no network, browser, or AI service.
  - Dependencies: Tasks 2, 5–7.

- [x] Task 9: Run focused/full checks and document the stable module behavior
  - Verify: `uv run pytest tests/test_analyze_language.py -q`, `uv run pytest -q`, `uv run python -m compileall -q src/bref`, and `git diff --check`.
  - Dependencies: Task 8.

## Checkpoints

### Checkpoint: Dependency-free foundation
- [x] Focused and full test suites pass; source HTML and upstream records remain unchanged.
- [x] No detector/tokenizer/lemmatizer dependency has been selected or added.
- [ ] Human review before crossing the language-library gate.

### Checkpoint: `analyze-language` complete
- [x] Language detection takes precedence over SERP query language; declared and undetermined states remain explicit.
- [x] Unsupported language operations are explicit; no full body text is emitted.
- [x] Focused and full test suites pass without network/browser/AI.
- [x] The user's instruction authorized completion without another review checkpoint.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| `StructurePage` has no body text, so language analysis must read the source HTML | Medium | Parse the original in-memory HTML locally; keep output compact and section-linked; no source mutation. |
| Language detector coverage varies, especially for short or mixed text | High | Review official docs and test known limits; preserve unknown/unsupported states rather than guessing. |
| Tokenization/lemmatization may require local data or large dependencies | Medium | Gate selection on shared evidence and human review; report unsupported operations explicitly. |
| Query language differs from page language | Medium | Use page language for processing; retain source query metadata; no query-language fallback or translation. |
| Text fragments from untrusted HTML include scripts or markup noise | Medium | Exclude script/style content and test extraction using offline fixtures. |

## Closed gates and limits

- The existing 23-page corpus was run end-to-end: 22 successful pages detected as 8 `pl`, 9 `ru`, and 5 `en`; one page remained unavailable.
- This confirms pipeline behavior on the current corpus, not independent accuracy for all 75 Lingua languages. Unknown/unsupported operations remain explicitly marked.
- No Docker/container was used.
