# Analyze V1 Task List — `analyze-export`

Plan: `tasks/plan-analyze-export.md`
Spec: `spec/SPEC-analyze-export.md` (approved)

- [x] Add offline tests for provenance, order, empty-candidate pages, deterministic bytes, validation-before-write, and filesystem failures.
- [x] Implement the standard-library exporter for `pages.jsonl`, `structure.jsonl`, `facts.jsonl`, and `analysis.json`.
- [x] Verify focused and full test suites, Ruff, compileall, and `git diff --check`.

The exporter is implemented as a callable module. CLI orchestration and the complete analytical artifact set remain in the `analyze` capability and future upstream modules.
