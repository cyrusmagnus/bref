# Analyze V1 Task List — `analyze-export`

Plan: `tasks/plan-analyze-export.md`
Spec: `spec/SPEC-analyze-export.md` (schema v6)

- [x] Export ordered page, structure, language, facts, and corpus artifacts with standard-library JSON/JSONL.
- [x] Validate page identities and corpus alignment before filesystem changes.
- [x] Preserve manifest-last atomic publication and deterministic standard-library JSON/JSONL.
- [x] Run focused/full tests, Ruff, compileall, and `git diff --check` after pipeline integration.

Lexical/corpus metrics are emitted when supported by page-language operations; unsupported languages are explicitly marked rather than emitted as fabricated zeroes.
