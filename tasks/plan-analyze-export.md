# Implementation Plan: Analyze V1 — `analyze-export`

Source spec: `spec/SPEC-analyze-export.md` (human-approved)
Capability order: `analyze-corpus` → `analyze-export` → `analyze`.

## Scope

Implement the approved standard-library exporter for the currently completed `analyze-structure` and `analyze-facts` records. Do not select NLP, serialization, validation, or aggregation dependencies. CLI integration remains the responsibility of the later `analyze` capability.

## Tasks

- [x] Define and approve the V1 artifact contract: `pages.jsonl`, `structure.jsonl`, `facts.jsonl`, and completion manifest `analysis.json`.
- [x] Add offline tests for provenance, source order, serialization, deterministic replacement, invalid page pairings, non-finite JSON values, and failed writes.
- [x] Implement record validation, deterministic UTF-8 JSON/JSONL serialization, temporary-file staging, atomic per-file replacement, and manifest-last publication.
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
- [x] Tests and static checks pass offline without new dependencies.

## Follow-up

- The `analyze` CLI must call this exporter only after upstream analysis results are available and must provide the explicit output directory.
- Future artifacts are added only with a producing module and an approved schema; do not emit placeholders.
