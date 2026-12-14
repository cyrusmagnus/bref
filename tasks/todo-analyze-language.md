# Analyze V1 Task List — `analyze-language`

Plan: `tasks/plan-analyze-language.md`
Spec: `spec/SPEC-analyze-language.md` (approved)

The candidate review is complete in `docs/analyze-library-review.md`. Lingua 2.2.0 and Simplemma 2.0.0 are selected for local language detection and supported-language tokenization/lemmatization; the user's direct instruction authorized proceeding without another approval request.

## Phase 1: Dependency-free analysis foundation

- [x] Task 1: Add tests for page pairing, provenance, and failure retention.
  - Acceptance: One result per page in input order; exact source/query provenance; failed Fetch and missing-HTML pages retained without fabricated metrics.
  - Verify: `uv run pytest tests/test_analyze_language.py -q` fails for missing behavior before implementation; all fixtures are local.

- [x] Task 2: Extract visible text, basic metrics, and exact surface-form query matches.
  - Acceptance: Standard-library parser excludes script/style; computes page/section character and paragraph metrics; preserves an HTML-declared language as a declaration; if absent, does not fall back to query language; body text remains internal and is not emitted; source records/HTML remain unchanged.
  - Query matches use only Unicode casefolding and collapsed whitespace, with per-source counts, section order, and at most five contexts per query, each at most 160 characters; no stemming, translation, or semantic expansion.
  - Verify: Focused tests cover Unicode, malformed HTML, section ordering, script/style, multiple source queries, repeated occurrences, context bounds, and output omission of full text.

### Checkpoint: Dependency-free foundation
- [x] Focused and full test suites pass.
- [x] Upstream artifacts are unchanged; no network/browser/AI.
- [x] No language detector, tokenizer, or lemmatizer dependency has been selected or added.

## Gate: Shared language-library review

- [x] Task 3: Complete the shared candidate review and select the minimal language dependencies.
  - Acceptance: Official documentation, coverage/limitations, data/model requirements, compatibility, license, and rationale are recorded in `docs/analyze-library-review.md`; direct user instruction authorizes the selection.
  - Verify: Lingua and Simplemma are locked in `pyproject.toml`/`uv.lock`; no Docker or runtime downloads.

Current corpus verification: 23 pages, 22 successful HTML files; Lingua detected 8 `pl`, 9 `ru`, and 5 `en`. This validates execution on the available corpus but is not a full accuracy benchmark for every supported language.

## Phase 2: Language-aware processing

- [x] Task 4: Add failing tests for page-language precedence and undetermined status.
  - Acceptance: Page language wins over query language; failed identification does not fall back; detected language is retained when an individual operation is unsupported.
  - Verify: Offline focused tests fail before implementation.

- [x] Task 5: Implement local page-language identification using reviewed tooling.
  - Acceptance: Results/method statuses are explicit; source provenance is preserved; unknown remains undetermined.
  - Verify: Multilingual, short, mixed-script, and declared-language fixtures match documented tool limits.

- [x] Task 6: Implement tokenization, original-form counts, supported lemmas/n-grams, and operation statuses.
  - Acceptance: Unsupported/inapplicable metrics are not reported as zero; source order is deterministic.
  - Verify: Unicode and supported/unsupported-language fixtures.

- [x] Task 7: Add language-aware query normalization where reviewed tooling supports it.
  - Acceptance: Preserve Task 2's exact surface-form result; add supported token/lemma matching without translation or semantic expansion.
  - Verify: Multiple-query, mismatch, repeated-match, no-match, and explicit unsupported-operation tests.

## Phase 3: Integration and verification

- [x] Task 8: Verify batch isolation and source immutability.
  - Acceptance: Failed/unreadable pages remain represented; successful pages are analyzed; upstream files are unchanged.
  - Verify: Hash inputs before/after; no network/browser/AI.

- [x] Task 9: Run final focused/full checks and document stable behavior.
  - Acceptance: Spec and implementation agree; no unsupported operation is silently fabricated.
  - Verify: `uv run pytest tests/test_analyze_language.py -q`, `uv run pytest -q`, `uv run python -m compileall -q src/bref`, `git diff --check`.

### Checkpoint: `analyze-language` complete
- [x] Language detection, tokenization, lemmas, n-grams, query matches, and explicit unsupported states are implemented.
- [x] Focused and full test suites pass without network/browser/AI.
- [x] No upstream SERP, Fetch, or HTML artifact changed.
- [x] The user's direct instruction authorized completing the work without further approval.
