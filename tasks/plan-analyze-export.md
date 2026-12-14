# Implementation Plan: Analyze V1 — `analyze-export`

Source spec: `spec/SPEC-analyze-export.md` (schema v6)
Capability order: `analyze-corpus` → `analyze-export` → `analyze`.

## Scope

Export records from `analyze-structure`, `analyze-language`, `analyze-facts`, and `analyze-corpus`; JSON/JSONL serialization itself uses only the standard library. Unsupported-language metrics remain explicit; `analyze` owns orchestration.

## Tasks

- [x] Define and approve the V1 artifact contract: `pages.jsonl`, `structure.jsonl`, `facts.jsonl`, and completion manifest `analysis.json`.
- [x] Add offline tests for provenance, source order, serialization, deterministic replacement, invalid page pairings, non-finite JSON values, and failed writes.
- [x] Implement record validation, deterministic UTF-8 JSON/JSONL serialization, temporary-file staging, atomic per-file replacement, and manifest-last publication.
- [x] Export detected-language records and full corpus metric records with schema version 6.
- [x] Run focused/full tests, Ruff, compileall, and diff whitespace checks.

## Verification

```text
uv run pytest tests/test_analyze_export.py -q
uv run pytest -q
uv run ruff check src/bref/analyze/export.py tests/test_analyze_export.py
uv run python -m compileall -q src/bref
git diff --check
```

## Checkpoint: `analyze-export`

- [x] Every input page appears in ordered page and structure JSONL records.
- [x] Fact candidates preserve source context and provenance without full HTML/body text.
- [x] Invalid input and serialization errors occur before filesystem mutation.
- [x] A failed replacement leaves no completion manifest; unrelated report files remain untouched.
- [x] Export tests and static checks pass offline; serialization itself uses only the standard library.

## Follow-up

- The `analyze` CLI now calls this exporter after the available upstream modules complete and passes the selected output directory.
- Future artifacts are added only with a producing module and an approved schema; do not emit placeholders.
