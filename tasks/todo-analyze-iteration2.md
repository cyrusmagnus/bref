# Analyze Iteration 2 Checklist

## Baseline
- [x] Full test suite — latest: `uv run pytest -q`: 182 passed, 1 skipped (Windows symlink permission limitation).
- [x] `uv run ruff check` passes.
- [x] Fixed-corpus benchmark recorded: 20 pages / 30 blocks, 76.255 s, 36,052,747 artifact bytes, 85,263,269 Python peak tracemalloc bytes. 10 pages / 10 blocks after separate surface/lemma export: 17.377 s, 10,920,927 artifact bytes, 76,686,165 peak bytes. After adding YAKE and RapidFuzz evidence, 5 pages / 5 blocks: 15.299 s, 4,093,231 artifact bytes, 75,444,949 peak bytes. The 5x5 output is 45.3% larger than the prior 2,817,834-byte run because it includes 712,592 bytes of keyphrases and 327,995 bytes of overlap records. The 10x10 benchmark measured 47.118 s before batched KWIC, then 29.972 s after batching (36.4% faster) with identical 19,581,958 artifact bytes and essentially unchanged peak memory (76,754,544 vs 76,754,012 bytes). New features make the 10x10 output 79.3% larger than the earlier 10,920,927-byte surface/lemma baseline.

## Phase A — evidence and coordinate integrity
- [x] A2: Non-overlapping atomic fragment coverage, coverage metrics, structural parent/child fragment references.
- [x] A3: Token, fact, query and structure evidence use canonical code-point spans or stable fragment/section IDs; token alignment is forward-only and does not recover source coordinates with `str.find`. Non-text metadata uses stable page-scoped order/IDs rather than fabricated text spans.
- [x] A4: Runner supplies the canonical document; headings, links, tables, lists and media reuse its text/fragments/spans. The structure parser remains only for structure-specific attributes, relationships and accessibility labels.
- [x] A5: Numeric/alphanumeric terms, punctuation and typed source tokens are retained; token matching/n-grams respect meaningful boundaries.
- [x] A6: Exact/token/lemma and ordered/unordered query evidence has deterministic occurrences and references; matching respects fragment/block boundaries, previews remain bounded.
- [x] A7: Added locally tested word-segmentation adapters for Chinese (jieba), Japanese (TinySegmenter), Korean (kiwipiepy), and Thai (PyThaiNLP); Arabic and other scripts retain Simplemma or labeled fallback. Methods, versions, language, unit and quality are exported. PyICU remains excluded; broad per-language accuracy is not claimed.
- [x] A8: Zones and extraction/segmentation methods propagate into evidence and scoped corpus aggregates.
- [x] A checkpoint: focused and full tests pass.

## Phase B — structured observations
- [x] B1: Table/cell model with row/column, spans, header associations and canonical fragment references.
- [x] B2: Nested lists with item/parent/order references.
- [x] B3: Media and source-separated metadata observations.
- [x] B4: Structured-data format/error regression coverage.
- [x] B5: Fact candidates have stable IDs, canonical source spans, typed fields, conservative numeric normalization and ambiguity flags; strict ISO dates normalize, invalid ISO dates are rejected, and ambiguous locale-numeric dates remain raw. False-positive bounds and repeated locale-date spans are regression-tested.
- [x] B6: Contextual links preserve raw/resolved URLs, link type/context and offline host/registered-domain classification (`tldextract==5.4.0`, bundled PSL, network suffix fetching disabled).

## Phase C — corpus and retrieval evidence
- [x] C1: Deterministic corpus definitions by cluster, GEO, language and zone without duplicate page membership.
- [x] C2: Term and n-gram rows are independently tagged as surface or fully lemmatized; windows containing an unlemmatized token are omitted from pure lemma n-grams. Other legacy corpus metrics explicitly identify their lemma-or-surface fallback representation. Configurable 1–5 n-grams and section relevance remain available.
- [x] C3: `find_kwic` retrieves complete surface/lemma token-sequence occurrences with deterministic IDs and canonical spans, without crossing blocks or sentences; language JSONL persists source-token contexts.
- [x] C4: Bounded sentence/block co-occurrence and collocation records with token-span provenance.
- [x] C5: Added deterministic YAKE candidates per page/main-content/section, with explicit language support statuses, bounded parameters and exact KWIC occurrence IDs; added RapidFuzz near-duplicate candidates with method, score, threshold and candidate-generation limits. Exact overlap remains separately identified; neither fuzzy similarity nor YAKE score is semantic truth.
- [x] C6: Descriptive length, structure and diversity metrics; no universal readability score inferred.

## Phase D — research and access
- [x] D1: Configurable deterministic summaries, separate language/corpus/zone previews and evidence summaries.
- [x] D2: Deterministic per-page Markdown preserving canonical body text, with hash and code-point length.
- [x] D3: Page-to-JSONL byte-offset index, selective lookup metadata, and measured separation of large keyness/overlap outputs.
- [x] D4: Commercial/authorship/GEO-AEO raw evidence views; no semantic score or verified claim inferred.

## Phase E — performance and publication safety
- [x] E1: Runtime, artifact size and peak Python memory measured for local benchmark runs.
- [x] E2: Evaluated and deferred — 5 pages/5 blocks: 1 worker 8.712 s vs 2 workers 9.944 s; 10 pages/10 blocks: 1 worker 17.390 s vs 2 workers 18.333 s. Artifact bytes were identical; parallel mode was not added because it was slower in both local runs.
- [x] E3: Co-occurrence aggregation now spills bounded batches to disposable SQLite scratch; large corpus-statistic sequences spill to temporary files, and corpus/overlap/JSONL export avoids duplicate result arrays. HTML is loaded one page at a time. On the fixed 10-page/10-block workload, changing the co-occurrence batch threshold from 20,000 to 2,000 reduced sampled peak RSS from 492,982,272 to 253,833,216 bytes (48.5%), USS from 451,436,544 to 207,966,208 bytes (53.9%), and Python peak tracemalloc from 235,940,347 to 75,247,444 bytes (68.1%). Artifact bytes were identical (192,900,751); elapsed time increased from 100.745 s to 205.373 s. See `docs/analyze-memory-optimization.md`; the RAM/time trade-off is explicit and the benchmark threshold is configurable.
- [x] E4: Content-addressed immutable generations, checksum manifest, atomic manifest-last publication and page/module status isolation.
- [x] E5: No cache added; avoid cache complexity until repeated-work measurements demonstrate a benefit.

## Final checkpoint
- [x] `uv run pytest -q`: 214 passed, 1 skipped.
- [x] `uv run ruff check` passes.
- [x] `uv run python -m compileall -q src tests` passes.
- [x] `git diff --check` passes (Git emitted only line-ending conversion warnings).
- [x] Offline integration/evidence integrity covered by tests, including manifest checksums, generation storage, indexes and failure behavior.
- [x] Documentation distinguishes implemented, partial and deferred work; PyICU is not added.
