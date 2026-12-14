# Analyze V1 Task List — `analyze-corpus`

- [x] Define schema and formula contracts in `spec/SPEC-analyze-corpus.md`.
- [x] Add TDD coverage for source-linked aggregates, lexical statistics, query scoring, PMI, keyness, and overlap.
- [x] Implement structure/fact/query coverage plus language-grouped TF/DF/IDF, TF-IDF, BM25, PMI collocations, log-likelihood keyness, and Jaccard overlap.
- [x] Export complete available metrics with explicit partial/unavailable statuses; do not fabricate unsupported language results.
- [x] Wire CLI orchestration from the Fetch manifest through export.
- [x] Verify full local corpus execution and all tests without Docker or runtime network access.
