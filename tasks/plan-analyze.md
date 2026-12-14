# Implementation Plan: Analyze V1 — `analyze`

Source spec: `spec/SPEC-analyze.md`

## Tasks

- [x] Add runner tests for local manifest-to-artifact flow and explicit output paths.
- [x] Implement `run_analysis`: ingest → structure → language → facts → corpus → export.
- [x] Add `bref analyze --input [--output]` without container startup.
- [x] Run CLI help, focused/full tests, Ruff, compileall, and diff checks.

## Limits

Lingua detects languages locally; Simplemma tokenizes/lemmatizes supported languages. Corpus metrics are computed for available detected-language pages; unsupported/unavailable pages remain explicit. No Docker or runtime network is used; scores are descriptive, not Google ranking signals.
