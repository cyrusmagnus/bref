# Implementation Plan: Analyze V1 — `analyze-ingest`

Source spec: `spec/SPEC-analyze-ingest.md`
Capability order: `serp` → `fetch` → `analyze-ingest` → `analyze-structure` → `analyze-language` → `analyze-facts` → `analyze-corpus` → `analyze-export` → `analyze` (`spec/capability-map.md`).

## Scope

Analyze remains one V1 release containing all approved modules; the module boundaries are implementation seams, not separate releases. This plan covers the first approved module, `analyze-ingest`, plus the cross-cutting library-documentation review requested for Analyze V1. Other modules require their own approved specs before their implementation tasks are planned.

## Overview

Load an explicit Fetch manifest and its referenced HTML into a stable, provenance-preserving input model. Keep source artifacts read-only, isolate page-local file errors, and reject unsafe paths. The ingestion module introduces no third-party dependency. In parallel, review the official documentation for every library candidate in the supplied context, record what each would do and whether it earns a place in the stack, and finish that review before selecting dependencies for later Analyze modules.

## Architecture Decisions

- Preserve existing stable IDs. The top-level `analyze` command orchestrates the modules; `analyze-ingest` is its first dependency.
- Resolve manifest `html_path` entries from the project root (working directory), matching Fetch V1; require the resolved file to remain under `data/html/`.
- Derive `page_id` as `page_` plus the full SHA-256 digest of the exact source URL.
- Keep the in-memory ingest model source-linked and immutable at module boundaries. Do not copy or rewrite source HTML, SERP JSON, or Fetch JSON.
- No neural-network call is part of the CLI. Concurrency applies to local pages/analysis branches; choose a mechanism based on the workload and measurements, not by assuming `asyncio`.
- Do not install the candidate library pool wholesale. For every candidate, study its official documentation and record role, useful API, language coverage, Python compatibility, license, local data/model requirements, maintenance, dependencies, limitations, and a keep/defer/reject recommendation. Prefer a contextual library when it supplies needed value; record when a standard-library or smaller option is better.
- Candidate research is independent of ingestion implementation and may proceed in parallel; no dependency may be selected for later modules before its documentation review is complete.

## Task List

### Phase 1: Official documentation and library-fit review

- [x] Task 1: Review language-detection documentation
  - Evaluate GlotLID, fasttext-turbo, fast-langdetect, and Lingua.
  - Record APIs, language coverage, short/mixed-text behavior, model/download and offline requirements, licenses, Python support, maintenance, dependency cost, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 2: Review Unicode, tokenization, and lemmatization documentation
  - Evaluate ftfy, regex, PyICU, Simplemma, Sentencex, and stopwordsiso.
  - Record supported languages/scripts, API fit, data/model requirements, Unicode behavior, licenses, Python support, maintenance, dependency cost, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 3: Review HTML-structure and extraction documentation
  - Evaluate Selectolax, Extruct, Trafilatura, and tldextract.
  - Record what each extracts, preservation/loss risks, language/HTML limitations, offline behavior, licenses, Python support, maintenance, dependency cost, overlap with existing capabilities, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 4: Review lexical, keyword, and relevance documentation
  - Evaluate scikit-learn, BM25S, YAKE, and pyahocorasick.
  - Record actual supported operations, tokenization assumptions, language limitations, API fit, licenses, Python support, maintenance, dependency cost, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 5: Review corpus and statistical-analysis documentation
  - Evaluate NLTK, SciPy, NumPy, Kitconc, and tmtoolkit.
  - Record the relevant documented APIs (collocations, PMI/KWIC/keyness/statistics), required corpora/data, language constraints, compatibility, licenses, maintenance, dependency cost, overlapping functionality, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 6: Review fact, readability, and lexical-diversity documentation
  - Evaluate Dateparser, Babel, Pint, Textstat, and LexicalRichness.
  - Record language/localization coverage, supported measures and normalization behavior, formula limitations, licenses, Python support, maintenance, dependency cost, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 7: Review overlap, graph, aggregation, validation, and serialization documentation
  - Evaluate RapidFuzz, Datasketch, NetworkX, Polars, Pydantic, and orjson.
  - Record the relevant documented APIs, data-size/use-case fit, compatibility, licenses, maintenance, dependency cost, overlap with standard-library alternatives, and a recommendation for each.
  - Output: corresponding rows in `docs/analyze-library-review.md`.

- [x] Task 8: Review Python standard-library concurrency and support APIs
  - Review official Python documentation for asyncio, `concurrent.futures`, multiprocessing, `logging`, `time.perf_counter`, `hashlib`, `json`, `decimal`, and `sqlite3` where relevant.
  - Record which Analyze workloads are I/O-bound vs CPU-bound and the applicable constraints; do not select a concurrency mechanism without this workload mapping.
  - Output: a concise concurrency/stdlib section in `docs/analyze-library-review.md`.

### Checkpoint: Library evidence

- [x] Every contextual library candidate has an official documentation source and a recorded use/defer/reject decision with rationale.
- [x] No library is added solely because it appeared in the candidate pool; overlaps and standard-library alternatives are explicit.
- [x] The user's direct instruction to complete Analyze without further approval authorizes the recorded Lingua/Simplemma selection.

### Phase 2: Analyze input contract

- [x] Task 9: Add offline tests for Fetch-manifest ingestion
  - Cover valid/invalid manifest shape, preservation of all SERP sources, failed Fetch records, exact-URL page IDs, missing/unreadable HTML isolation, path traversal and symlink escape rejection, and immutability of source artifacts.
  - Tests use temporary files only; no network or browser.

- [x] Task 10: Implement the `analyze-ingest` input model and reader
  - Validate the Fetch manifest; resolve HTML paths from project root and constrain them to `data/html/`.
  - Load successful HTML unchanged, preserve failed Fetch records, and return page-local ingestion errors without aborting unrelated records.
  - Keep the module dependency-free unless the approved library review demonstrates a necessary benefit.

### Checkpoint: Ingestion module

- [x] `uv run pytest tests/test_analyze_ingest.py -q` passes.
- [x] SERP, Fetch, and HTML input artifacts remain unchanged.
- [x] Every source relationship and failed-page status remains available to downstream modules.
- [ ] Symlink-escape test runs on a host that permits symlink creation; this Windows host returned WinError 1314, so the test is present but skipped here.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Relative `html_path` is resolved from the wrong directory | High | Use project root as the documented working directory; test from a temporary project tree. |
| A forged manifest points outside generated HTML | High | Resolve canonical paths and reject traversal and symlink escapes outside `data/html/`. |
| A missing HTML file aborts the whole corpus | Medium | Preserve the page record with a local ingestion error and continue unrelated pages. |
| Candidate packages overlap or require large local data/models | Medium | Review official docs, runtime/data requirements, licenses, compatibility, and added value before selecting dependencies. |
| Broad library review delays the first module | Medium | Run documentation review in parallel with dependency-free ingestion work; gate only dependency selection and later module work on relevant results. |
| Standard-library async is chosen without workload evidence | Medium | Classify operations and benchmark representative work before selecting threads/processes/asyncio. |

## Open Questions

- The official-documentation review will establish evidence for candidate selection; final dependency choices remain a later decision, made per module after the evidence is reviewed.
- Detailed specs and implementation plans for the remaining Analyze modules follow in capability-map dependency order; this plan does not silently define their module contracts.
