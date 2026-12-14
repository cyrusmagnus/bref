# Spec: `analyze-export` — Analyze V1 module

Status: implemented incrementally (schema v7)
Capability: `analyze-export` in `spec/capability-map.md`
Release: one Analyze V1; this module boundary is not a separate release.

## Objective

Persist deterministic, provenance-preserving JSON/JSONL artifacts from completed Analyze modules so a human or the primary LLM can consume the evidence. Export only results actually produced by upstream modules; do not fabricate empty outputs for capabilities that are not implemented or were unavailable.

The exporter is local and deterministic. It does not analyze content, call an LLM, perform network or browser operations, or modify SERP, Fetch, or HTML source artifacts.

## Tech Stack

- Python 3.12+, `uv`, immutable records from `analyze-structure`, `analyze-language`, `analyze-facts`, and `analyze-corpus`.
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

Input: ordered `StructurePage`, `LanguagePage`, and `FactsPage` sequences plus one `CorpusAnalysis` for the same pages. The Analyze runner also supplies canonical documents. Module page-ID sequences must match exactly, with no duplicates. Validate before touching the filesystem and preserve input order.

Output directory: the caller-selected analysis directory, conventionally `reports/<query>/analysis/`. The exporter owns only the files listed below. Existing SERP/Fetch files and other files in the report directory must remain untouched.

### Schema v7 artifacts

- `pages.jsonl`: exactly one record per input page, containing page ID, source URL/final URL, SERP source provenance, Fetch status/attempts/errors, full extracted visible text from the required canonical document, title, declared/page language, method/confidence/status, language/fact operation statuses, and page-level extraction errors. Failed and unavailable pages remain represented.
- `structure.jsonl`: exactly one record per input page, containing the page ID and observed structure fields (`headings`, block counts/observations, links, structured data, controls, extraction errors). Preserve source/document order and values supplied by the module.
- `language.jsonl`: exactly one record per page with detected/declared language and method, operation statuses, section metrics, raw token and lemma frequencies, n-grams, exact/token/lemma query matches, and bounded contexts. It contains no full body text.
- `facts.jsonl`: one record per extracted fact candidate, in page and document order, with page ID, URLs, SERP source provenance, and the complete candidate evidence (`kind`, raw `text`, bounded `context`, source order, section reference, truncation flags, and extraction `method`). A page with no candidates has no `facts.jsonl` row; its page status remains in `pages.jsonl`.
- `corpus.json`: one aggregate record containing observed structure/fact/query coverage plus language-grouped TF/DF/IDF, TF-IDF, n-gram document statistics, BM25 query relevance, adjacent-term PMI collocations, and exact vocabulary overlap.
- `statistics/keyness.jsonl`: the complete page-versus-reference-corpus log-likelihood rows, streamed separately rather than nested in the aggregate JSON.
- `statistics/overlaps.jsonl`: groups of exact fragment-text duplicates after whitespace collapse and Unicode casefold; separate from lexical vocabulary Jaccard.
- `sections.jsonl`: one record per detected heading section plus an optional unheaded-content section, including stable page-scoped section ID, parent, heading, level, order, zone, offsets into `pages.jsonl` full text, and fragment IDs.
- `fragments.jsonl`: one record per recognized content fragment (heading, paragraph, list item, table cell/header, quote, definition, or caption), including stable ID, section link, kind, order, zone, source-text offsets, and text.
- `research/overview.md`, `summary.json`, `competitors.jsonl`, `corpus_summary.json`, and `data_index.json`: deterministic, bounded entry points and dataset descriptions generated without an LLM. The data index includes the separate Keyness artifact.
- `analysis.json`: a manifest containing `schema_version: 7`, page count, and each emitted artifact's filename, format, record count, byte size, and SHA-256 checksum. The manifest is written last and signals that the artifact set was completed.

Do not serialize source HTML, a full DOM, secrets, or data not present in the input records. Full extracted visible text is intentionally retained as evidence. Do not normalize facts, infer missing metadata, verify claims, or deduplicate repeated candidates.

The proposed end-state artifact names (`terms.json`, `collocations.json`, `contexts.jsonl`, `entities.json`, `triples.jsonl`, `intents.json`, `coverage.json`, `content_gaps.json`, `geo_analysis.json`, and `competitive_summary.json`) are not part of this export until their producing modules and schemas exist. The manifest lists files actually emitted.

## Filesystem Safety and Failure Behavior

- Validate page identity/order and serialize every record before replacing any artifact. Invalid inputs or serialization errors must leave existing artifacts untouched.
- Stream JSONL records to temporary files in the destination filesystem, and serialize JSON incrementally. Prepare every artifact and checksum before replacing published files.
- Remove any previous `analysis.json` completion marker immediately before replacing artifact files; publish the new manifest last. If replacement fails, no stale manifest remains to make a partial artifact set look complete. This does not roll back JSONL files already replaced before an I/O failure.
- Do not delete or recursively replace the output directory; do not alter sibling report files.
- Create the output directory when absent. On an I/O failure, raise a useful error and clean up temporary files where possible; preserve original error details.
- Existing generated artifact files may be overwritten on a successful export. This operation is deterministic for the same ordered inputs.

## Project Structure

```text
src/bref/analyze/export.py       → record validation, deterministic serialization, safe writes
src/bref/analyze/structure.py   → structure records (read-only inputs)
src/bref/analyze/language.py    → language records (read-only inputs)
src/bref/analyze/facts.py       → fact-candidate records (read-only inputs)
src/bref/analyze/corpus.py      → corpus aggregates (read-only inputs)
tests/test_analyze_export.py    → offline serialization and filesystem-safety tests
reports/<query>/analysis/       → generated JSON/JSONL artifacts
```

## Code Style

Use small standard-library helpers and preserve typed records, source order, and raw evidence. Serialize dataclasses recursively without including implementation-only or source-HTML fields. Keep artifact names and field semantics explicit; do not introduce a generic plugin framework.

## Testing Strategy

All tests use temporary directories and constructed input records; no network, browser, model, or LLM is allowed. Cover:

- One `pages.jsonl`, `structure.jsonl`, and `language.jsonl` record per page, including failed/unavailable statuses, in original order; one corpus aggregate record.
- Fact-candidate order, source links, exact raw text/context, and an empty-candidate page represented in `pages.jsonl`.
- Unicode preservation, valid JSONL line boundaries, deterministic bytes, manifest counts, and non-finite-number rejection.
- Duplicate or mismatched page IDs rejected before any filesystem change.
- Existing report siblings and source files remain unchanged; previously generated artifacts are replaced on success.
- Serialization/write failure does not publish a new completion manifest and temporary files are cleaned up where possible.
- No raw HTML or full DOM leakage into output; extracted visible text is intentional evidence.

## Boundaries

- **Always:** Preserve page/source/fact provenance and order; emit only available results; retain failed page records; write only exporter-owned files; use local files and standard-library JSON.
- **Ask first:** Add dependencies beyond the reviewed Dateparser/Lingua/Simplemma set; write into Fetch/SERP-owned paths; add LLM-derived artifacts or semantic interpretation.
- **Never:** Modify source inputs; fabricate unsupported outputs; mark fact candidates as verified; silently drop failed pages; overwrite unrelated report files.

## Success Criteria

1. Every input page is represented in `pages.jsonl` and `structure.jsonl` in input order.
2. Each fact candidate is exported exactly once with its source context and provenance, in deterministic order.
3. Output is valid UTF-8 JSON/JSONL, includes an artifact manifest, and contains only completed artifact types.
4. A failed validation or serialization step leaves existing outputs untouched; successful replacement does not alter unrelated report/source files.
5. Full extracted visible text and recognized fragments are exported; source HTML and a full DOM are not.
6. Tests run offline without Docker, runtime network, or runtime model downloads; the pinned language packages provide local detection/lemmatization data.

## Out of Scope

CLI implementation details, language-dependent lexical/corpus statistics, LLM outputs, final competitive summary generation, schema validation with third-party tools, concurrent serialization, compression, and incremental database storage.

## Resolved Contract Decisions

1. Schema v7 retains module-oriented artifacts, adds canonical text evidence as `full_text`, `sections.jsonl`, and `fragments.jsonl`, and adds deterministic `research/` entry points; every character offset refers to `full_text`. Section order `null` identifies the optional unheaded section.
2. V1 uses per-file atomic replacement, removes the old completion manifest before replacing artifacts, and publishes the new manifest last. A failed replacement can leave a partial set of JSONL files, but without a completion manifest it is not presented as complete.
3. The V1 artifact set is `pages.jsonl`, `structure.jsonl`, `language.jsonl`, `facts.jsonl`, `corpus.json`, `statistics/keyness.jsonl`, `statistics/overlaps.jsonl`, `sections.jsonl`, `fragments.jsonl`, and deterministic `research/` entry points; the manifest lists every emitted data artifact. JSON/JSONL serialization uses only the standard library.
