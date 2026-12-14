# Analyze V1 Task List — `analyze-ingest`

This checklist covers the first approved module and the cross-cutting library review. Analyze V1 remains one release with the full module set in `spec/capability-map.md`; specs and implementation plans for downstream modules are handled in dependency order.

## Phase 1: Official documentation and library-fit review

- [x] Task 1: Review language-detection documentation — GlotLID, fasttext-turbo, fast-langdetect, Lingua.
  - Acceptance: Each candidate has official docs, API/use, language and mixed/short-text coverage, offline/model requirements, Python/license/maintenance/dependency notes, and keep/defer/reject rationale in `docs/analyze-library-review.md`.
  - Verify: Every package is accounted for; links point to primary project docs/repositories and package metadata where applicable.

- [x] Task 2: Review Unicode/tokenization/lemmatization documentation — ftfy, regex, PyICU, Simplemma, Sentencex, stopwordsiso.
  - Acceptance: Each candidate's supported scripts/languages, useful API, data requirements, compatibility, license, maintenance, cost, overlap, and recommendation are recorded.
  - Verify: Compare each candidate's documented role against the Analyze V1 requirements; do not install packages as part of research.

- [x] Task 3: Review HTML-structure/extraction documentation — Selectolax, Extruct, Trafilatura, tldextract.
  - Acceptance: Document extraction coverage, preservation/loss risks, HTML/language limitations, offline operation, compatibility, license, maintenance, dependency cost, and recommendation for each.
  - Verify: Each recommendation identifies a concrete Analyze module and avoids duplicate extraction paths.

- [x] Task 4: Review lexical/keyword/relevance documentation — scikit-learn, BM25S, YAKE, pyahocorasick.
  - Acceptance: Document relevant APIs, tokenizer assumptions, language limitations, compatibility, license, maintenance, cost, overlap, and keep/defer/reject decision for each.
  - Verify: No tool is treated as evidence of Google's internal ranking signals; documented measurements remain descriptive.

- [x] Task 5: Review corpus/statistics documentation — NLTK, SciPy, NumPy, Kitconc, tmtoolkit.
  - Acceptance: Document the relevant collocation/KWIC/PMI/keyness/statistics APIs, corpora/data requirements, language constraints, compatibility, license, maintenance, cost, overlap, and recommendation for each.
  - Verify: Corpus measures are separated from semantic claims; distinguish built-in capabilities from the functionality we actually need.

- [x] Task 6: Review facts/readability/lexical-diversity documentation — Dateparser, Babel, Pint, Textstat, LexicalRichness.
  - Acceptance: Document localization/language support, useful measures, normalization ambiguity/formula limits, compatibility, license, maintenance, dependency cost, and recommendation for each.
  - Verify: Do not recommend unsupported readability formulas for a language; preserve raw values and context.

- [x] Task 7: Review overlap/graph/aggregation/validation/serialization documentation — RapidFuzz, Datasketch, NetworkX, Polars, Pydantic, orjson.
  - Acceptance: Document relevant APIs, workload fit, compatibility, license, maintenance, dependency cost, standard-library alternatives, and recommendation for each.
  - Verify: Separate statistical co-occurrence graphs from semantic graphs; do not add a vector database or embeddings.

- [x] Task 8: Review official Python documentation for relevant standard-library APIs — asyncio, concurrent.futures, multiprocessing, logging, time.perf_counter, hashlib, json, decimal, sqlite3.
  - Acceptance: Record which APIs apply to which workloads and the I/O-bound vs CPU-bound distinction in `docs/analyze-library-review.md`.
  - Verify: Do not choose an async/concurrency mechanism before workload classification and representative measurements.

### Checkpoint: Library evidence

- [x] All candidate packages from the supplied context have documented evidence and a use/defer/reject decision.
- [x] A candidate is not added solely because it appeared in the pool; value, overlap, language support, compatibility, license, maintenance, and runtime/model cost are considered.
- [x] The user's direct instruction to proceed without further approval authorizes the recorded Lingua/Simplemma selection.

## Phase 2: `analyze-ingest`

- [x] Task 9: Add offline tests for manifest and HTML ingestion.
  - Acceptance: Cover valid/invalid manifest shapes, all provenance fields, failed Fetch records, exact-URL stable IDs, missing/unreadable HTML isolation, path traversal/symlink escapes, and source-file immutability.
  - Verify: `uv run pytest tests/test_analyze_ingest.py -q` fails for missing behavior before implementation and passes after it; tests use only temporary fixtures.

- [x] Task 10: Implement typed ingest records and the Fetch-manifest reader.
  - Acceptance: Validate the manifest; resolve paths from project root and constrain them to `data/html/`; load successful HTML unchanged; preserve fetch failures and page-local read errors without aborting unrelated pages.
  - Verify: `uv run pytest tests/test_analyze_ingest.py -q`; confirm the original SERP, Fetch manifest, and HTML files are unchanged.

### Checkpoint: Ingestion contract

- [x] Module tests pass without network access or browser startup.
- [x] Every page and source relationship is preserved, including failed pages.
- [x] Files outside `data/html/` cannot be read through a crafted manifest path.
- [x] Human approved the module implementation plan before implementation.
- [ ] Run the symlink-escape test on a host that permits symlink creation; this Windows host returned WinError 1314, so the test is present but skipped here.

## Analyze V1 completion

- [x] `analyze-ingest`, `analyze-structure`, `analyze-language`, `analyze-facts`, `analyze-corpus`, `analyze-export`, and `analyze` are wired in capability order.
- [x] The local `gry-casino` Fetch manifest completes through `bref analyze` without Docker.
- [x] Unsupported language/model operations remain explicit; no semantic/LLM interpretation is fabricated.
