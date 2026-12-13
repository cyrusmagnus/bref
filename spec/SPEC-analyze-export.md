# Spec: `analyze-export` — Analyze V1 module

Status: approved
Capability: `analyze-export` in `spec/capability-map.md`
Release: one Analyze V1; this module boundary is not a separate release.

## Objective

Persist deterministic, provenance-preserving JSON/JSONL artifacts from completed Analyze modules so a human or the primary LLM can consume the evidence. Export only results actually produced by upstream modules; do not fabricate empty outputs for capabilities that are not implemented or were unavailable.

The exporter is local and deterministic. It does not analyze content, call an LLM, perform network or browser operations, or modify SERP, Fetch, or HTML source artifacts.

## Tech Stack

- Python 3.12+, `uv`, immutable records from `analyze-structure` and `analyze-facts`.
- Python standard-library `json`, `pathlib`, `tempfile`, and `os` only. Pydantic, Polars, and `orjson` remain unselected candidates pending separate review and workload evidence.
- JSONL is UTF-8, one JSON object per line, with Unicode preserved. Serialization must reject non-finite numeric values rather than emit non-standard JSON.

## Commands

Target verification commands:

```text
uv run pytest tests/test_analyze_export.py -q
uv run pytest -q
```

This module exposes a callable export function. The later `analyze` capability owns CLI arguments and orchestration. The caller supplies the output directory explicitly; the default CLI path is `reports/<query>/analysis/`.

## Inputs and Outputs

Input: ordered `StructurePage` and `FactsPage` sequences for the same pages. Their `page_id` sequences must match exactly, with no duplicates. Validate this before touching the filesystem. Preserve input order.

Output directory: the caller-selected analysis directory, conventionally `reports/<query>/analysis/`. The exporter owns only the files listed below. Existing SERP/Fetch files and other files in the report directory must remain untouched.

### V1 artifacts

- `pages.jsonl`: exactly one record per input page, containing page ID, source URL/final URL, SERP source provenance, Fetch status/attempts/errors, structure title and declared language, fact-analysis status, and page-level extraction errors. Failed and unavailable pages remain represented.
- `structure.jsonl`: exactly one record per input page, containing the page ID and observed structure fields (`headings`, block counts/observations, links, structured data, controls, extraction errors). Preserve source/document order and values supplied by the module.
- `facts.jsonl`: one record per extracted fact candidate, in page and document order, with page ID, URLs, SERP source provenance, and the complete candidate evidence (`kind`, raw `text`, bounded `context`, source order, section reference, and truncation flags). A page with no candidates has no `facts.jsonl` row; its page status remains in `pages.jsonl`.
- `analysis.json`: a small manifest containing `schema_version`, page count, and each emitted artifact's filename and record count. The manifest is written last and signals that the artifact set was completed.

Do not serialize source HTML, a full DOM, full page text, secrets, or data not present in the input records. Do not normalize facts, infer missing metadata, verify claims, or deduplicate repeated candidates.

The proposed end-state artifact names (`terms.json`, `collocations.json`, `contexts.jsonl`, `entities.json`, `triples.jsonl`, `intents.json`, `coverage.json`, `content_gaps.json`, `geo_analysis.json`, and `competitive_summary.json`) are not part of this V1 export until their producing modules and schemas exist. The manifest lists only files actually emitted.

## Filesystem Safety and Failure Behavior

- Validate page identity/order and serialize every record before replacing any artifact. Invalid inputs or serialization errors must leave existing artifacts untouched.
- Serialize all records before filesystem changes. Write temporary files within the output directory before replacing artifacts, then atomically replace each exporter-owned file.
- Remove any previous `analysis.json` completion marker immediately before replacing artifact files; publish the new manifest last. If replacement fails, no stale manifest remains to make a partial artifact set look complete. This does not roll back JSONL files already replaced before an I/O failure.
- Do not delete or recursively replace the output directory; do not alter sibling report files.
- Create the output directory when absent. On an I/O failure, raise a useful error and clean up temporary files where possible; preserve original error details.
- Existing generated artifact files may be overwritten on a successful export. This operation is deterministic for the same ordered inputs.

## Project Structure

```text
src/bref/analyze/export.py       → record validation, deterministic serialization, safe writes
src/bref/analyze/structure.py   → structure records (read-only inputs)
src/bref/analyze/facts.py       → fact-candidate records (read-only inputs)
tests/test_analyze_export.py    → offline serialization and filesystem-safety tests
reports/<query>/analysis/       → generated JSON/JSONL artifacts
```

## Code Style

Use small standard-library helpers and preserve typed records, source order, and raw evidence. Serialize dataclasses recursively without including implementation-only or source-HTML fields. Keep artifact names and field semantics explicit; do not introduce a generic plugin framework.

## Testing Strategy

All tests use temporary directories and constructed input records; no network, browser, model, or LLM is allowed. Cover:

- One `pages.jsonl` and `structure.jsonl` record per page, including failed/unavailable statuses, in original order.
- Fact-candidate order, source links, exact raw text/context, and an empty-candidate page represented in `pages.jsonl`.
- Unicode preservation, valid JSONL line boundaries, deterministic bytes, manifest counts, and non-finite-number rejection.
- Duplicate or mismatched page IDs rejected before any filesystem change.
- Existing report siblings and source files remain unchanged; previously generated artifacts are replaced on success.
- Serialization/write failure does not publish a new completion manifest and temporary files are cleaned up where possible.
- No HTML/body-text or full DOM leakage into output.

## Boundaries

- **Always:** Preserve page/source/fact provenance and order; emit only available results; retain failed page records; write only exporter-owned files; use local files and standard-library JSON.
- **Ask first:** Add dependencies; change artifact schema/field meaning; emit raw HTML/body text; write into Fetch/SERP-owned paths; add LLM-derived artifacts or semantic interpretation.
- **Never:** Modify source inputs; fabricate unsupported outputs; mark fact candidates as verified; silently drop failed pages; overwrite unrelated report files.

## Success Criteria

1. Every input page is represented in `pages.jsonl` and `structure.jsonl` in input order.
2. Each fact candidate is exported exactly once with its source context and provenance, in deterministic order.
3. Output is valid UTF-8 JSON/JSONL, includes an artifact manifest, and contains only completed artifact types.
4. A failed validation or serialization step leaves existing outputs untouched; successful replacement does not alter unrelated report/source files.
5. No body text, HTML, or full DOM is exported.
6. Tests run offline and without third-party dependencies.

## Out of Scope

CLI orchestration, corpus/lexical/LLM outputs, final competitive summary generation, schema validation with third-party tools, concurrent serialization, compression, and incremental database storage.

## Resolved Contract Decisions

1. V1 uses module-oriented `structure.jsonl` and `facts.jsonl`; finer-grained artifact files can be added when their producer schemas are defined.
2. V1 uses per-file atomic replacement, removes the old completion manifest before replacing artifacts, and publishes the new manifest last. A failed replacement can leave a partial set of JSONL files, but without a completion manifest it is not presented as complete.
3. The approved V1 artifact set is `pages.jsonl`, `structure.jsonl`, `facts.jsonl`, and `analysis.json`. No third-party dependencies are approved by this spec.
