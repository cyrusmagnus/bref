# Implementation Plan: Analyze V1 — `analyze-corpus`

Source spec: `spec/SPEC-analyze-corpus.md`
Capability order: structure + language + facts → corpus → export → analyze.

## Tasks

- [x] Add offline tests for provenance, exact query grouping, page-local unavailable data, exact fact recurrence, and page-ID validation.
- [x] Implement deterministic standard-library aggregation for declared languages, structure formats, query coverage, exact fact recurrence, TF/DF/IDF, TF-IDF, BM25, PMI collocations, log-likelihood keyness, and Jaccard overlap.
- [x] Export language and corpus records without placeholders; preserve manifest-last atomic publication.
- [x] Add an `analyze` runner and CLI command over the existing Fetch manifest.
- [x] Run focused/full tests, Ruff, compileall, and diff checks.

## Completion

Language-aware metrics use Lingua/Simplemma output and remain unavailable or partial for unsupported pages. Statistics are descriptive corpus measures, not Google ranking signals. No Docker, runtime network, or external AI service is used.
