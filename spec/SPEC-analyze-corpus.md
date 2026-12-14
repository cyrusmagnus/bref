# Spec: `analyze-corpus` — Analyze V1 module

Status: implemented with partial representation separation (export schema v8; standard-library corpus formulas)
Capability: `analyze-corpus` in `spec/capability-map.md`

## Objective

Aggregate only observations already produced by `analyze-structure`, `analyze-language`, and `analyze-facts`. Preserve exact source evidence and report descriptive counts; do not infer semantic consensus, contradiction, intent, or truth.

## Supported outputs

- Per-query coverage evidence: pages containing each exact SERP source query, pages where exact surface matching was available, pages with one or more matches, and total observed occurrences. Keep counts separate; do not invent a percentage when some pages are unavailable.
- Content-format prevalence from structure block counts: number of pages with at least one observation and total observed blocks, with the number of pages where structure data was available.
- Exact fact-candidate recurrence grouped by exact `(kind, text)` equality. Preserve distinct page IDs and occurrence counts. Label the method as exact surface matching; this is not semantic agreement or fact verification.
- Declared-language counts, labeled as declarations rather than detected languages.
- Language-grouped term frequency, document frequency, smoothed IDF `log((N + 1) / (df + 1)) + 1`, and per-document TF-IDF (`term_count / representation_token_count * IDF`), with independent `surface` and supported `lemma` representations. Lemma rows exclude tokens without a lemma; they never substitute a surface form.
- Corpus n-gram occurrence/document frequency for configurable 1–5 token n-grams emitted separately as surface and fully lemmatized representations. Lemma windows containing any unlemmatized token are omitted rather than bridging that token.
- Query relevance per query/page using fallback lexical terms and BM25 with `k1=1.5`, `b=0.75`; rows identify their `lemma_or_surface_fallback` representation. Query terms are lemmatized using the detected page language where supported, with no translation. These are descriptive corpus scores, not Google ranking signals.
- Adjacent bigrams, co-occurrences, keyness and overlap use the explicitly labeled `lemma_or_surface_fallback` representation. They are descriptive and do not claim pure lemma-only statistics.
- Per-page log-likelihood keyness against the remaining documents of the same detected language, with direction (`page` or `corpus`).
- Exact lemma-set overlap for same-language page pairs: shared terms and Jaccard coefficient.
- Explicit operation statuses for every aggregate. If language detection or lemmatization is unavailable, the page is retained and lexical aggregates are `partial` or `unavailable`, never fabricated.

## Inputs and ordering

Accept ordered `StructurePage`, `LanguagePage`, and `FactsPage` sequences for the same unique page IDs. Reject duplicate or mismatched IDs before aggregation. Return one immutable `CorpusAnalysis`; preserve first-seen query and candidate order, and deterministic sorted format/language order.

## Output record

`CorpusAnalysis` contains ordered `page_ids`, overall `analysis_status`, and these immutable aggregates:

- `language_declarations`: exact declared-language value and page count.
- `format_coverage`: format kind, number of pages with observations, total block count, and those page IDs.
- `query_coverage`: cluster/query/geo/language key; source page IDs; page IDs with match analysis available; matched page IDs; total exact occurrence count.
- `candidate_recurrence`: candidate kind, exact text, distinct page IDs, occurrence count, and method `exact_surface_match`.
- `term_statistics`: language, representation (`surface` or `lemma`), collection/document frequencies, IDF, per-page counts, and TF-IDF values.
- `ngram_statistics`: language, representation, n-gram size/surface, total occurrence/document frequency, and page IDs.
- `query_relevance`: source query provenance, page ID, TF-IDF/BM25 scores, lemmatized query terms, and BM25 parameters.
- `collocations`, `keyness`, and `content_overlaps` as described above; page IDs on which structure/fact observations were available; per-operation statuses.

An operation with any failed/unavailable input or extraction errors is marked `partial`. A language without a bundled Simplemma dictionary is preserved with lexical operations marked `unsupported_language`; no zero score is fabricated. These statuses are metadata, not placeholder metric rows.

## Boundaries

- Local, deterministic aggregation over language records; corpus formulas use the Python standard library. No Docker, runtime network, LLM, embeddings, or vector database.
- No normalization of candidate text; no semantic or fuzzy matching.
- Failed/unavailable pages remain in the page denominator, while unavailable observations are counted separately from observed zeroes.
- Do not modify upstream records or source artifacts.

## Verification

`uv run pytest tests/test_analyze_corpus.py -q` and `uv run pytest -q`.
