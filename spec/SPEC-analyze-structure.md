# Spec: `analyze-structure` — Analyze V1 module

Status: approved for implementation
Capability: `analyze-structure` in `spec/capability-map.md`
Release: one Analyze V1; this module boundary is not a separate release.

## Objective

Transform each `IngestedPage` from `analyze-ingest` into a compact, normalized, source-linked description of its observable document structure. Provide downstream language, fact, and corpus modules with structural signals without copying the complete DOM or interpreting page meaning.

The extraction is local and deterministic. It does not execute page scripts, fetch links or subresources, or call an LLM or external service.

## Tech Stack

- Python 3.12+, `uv`, immutable typed records, UTF-8 HTML supplied by `analyze-ingest`.
- Reuse `IngestedPage` and its provenance; retain `page_id`, URL, Fetch status, and SERP source relationships in each result.
- Do not select or add an HTML parsing or structured-data dependency until the official-documentation review in `tasks/plan.md` is complete and the human has reviewed its recommendations. The module must not depend on network access or browser startup.

## Commands

Target commands after integration into Analyze V1:

```text
uv run pytest tests/test_analyze_structure.py -q
uv run pytest -q
```

This module returns normalized records to the pipeline. It does not add a CLI command or write artifacts itself; the `analyze` orchestrator and `analyze-export` own those responsibilities. Full Analyze V1 output remains under `reports/<query>/analysis/`.

## Input and Output Contract

Input: one `IngestedPage` at a time (or a sequence for batch processing). Output: one immutable structure record per input page, in input order. No input record is dropped or merged.

Normalized fields:

- Page identity and Fetch provenance copied unchanged: `page_id`, `url`, `final_url`, `sources`, `fetch_status`, `fetch_attempts`, `fetch_error`, and upstream `ingest_error`.
- Document metadata: the first non-empty document title and declared document language when present.
- Headings and sections: an ordered outline tree of heading level and normalized visible text. Each heading starts a section; a skipped heading level attaches to the nearest preceding heading with a lower level, or to the root if none exists. Preserve document order.
- Links: document-order anchors with raw `href` and normalized visible text. Do not resolve or fetch destinations.
- Structured data: preserve valid JSON-LD as decoded JSON; record Microdata and RDFa as ordered observations of their markup attributes and values. Do not expand vocabularies, validate claims, or infer factual correctness. A malformed block produces a page-local error.
- Content-format observations: emit counts and document-order observations for paragraphs, ordered/unordered lists, tables, blockquotes, figures/images, and embedded media (`video`, `audio`, `iframe`), associated with the current heading section where possible. Do not emit block body text.
- Observable controls: forms, buttons, inputs, selects, and textareas, with available type/name and raw label evidence. Resolve labels from explicit `<label for>`, nested `<label>`, `aria-label`, and same-document `aria-labelledby` references; do not execute scripts.
- Page-local extraction errors, so malformed or unsupported markup on one page does not abort other pages.

No complete DOM tree, raw page copy, or general body-text dump is emitted. These fields and rules are the approved V1 contract.

Reference shape (exact internal class names may follow existing module conventions):

```python
@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    children: tuple["Heading", ...]

@dataclass(frozen=True)
class BlockObservation:
    kind: str
    order: int
    section_heading_order: int | None

@dataclass(frozen=True)
class StructurePage:
    page_id: str
    url: str
    final_url: str | None
    sources: tuple[SerpSource, ...]
    fetch_status: str
    fetch_attempts: int
    fetch_error: str | None
    ingest_error: str | None
    title: str | None
    declared_language: str | None
    headings: tuple[Heading, ...]
    block_counts: tuple[tuple[str, int], ...]
    blocks: tuple[BlockObservation, ...]
    links: tuple[Link, ...]
    structured_data: tuple[StructuredData, ...]
    controls: tuple[Control, ...]
    extraction_errors: tuple[str, ...]
```

## Project Structure

```text
src/bref/analyze/structure.py       → local HTML structure extraction and normalized records
src/bref/analyze/ingest.py          → existing Fetch/HTML input records (read-only inputs)
tests/test_analyze_structure.py     → offline HTML fixtures and extraction tests
reports/<query>/analysis/           → written later by analyze-export, not this module
```

## Code Style

Use small immutable records and preserve source order. Store observed text/attributes without inventing missing values; normalize whitespace only in extracted display text, never in the source HTML. Keep per-page errors as data. Extraction of one page must not alter or discard its `IngestedPage` provenance.

## Testing Strategy

All tests are offline and use small temporary HTML fixtures. Cover:

- One output per input page, preserving input order and all provenance, including failed Fetch and upstream ingestion-error records.
- Document title/language extraction and heading order, levels, text, and hierarchy behavior.
- Link order, raw `href`, visible text, and the guarantee that no destination is fetched.
- Each supported structured-data format and malformed/unsupported data behavior.
- Forms and interactive controls, including absent optional attributes.
- Empty, malformed, mixed-case, and Unicode HTML; page-local failure isolation.
- No complete DOM/body dump in output and no modification of input HTML.

No test should require a browser, network access, model downloads, or live pages. After implementation, run the focused test and full suite.

## Boundaries

- **Always:** Keep one result per input page; preserve provenance and order; extract only evidence present in local markup; isolate page-local errors; keep source HTML read-only; return normalized structure rather than the full DOM.
- **Ask first:** Add dependencies; change the output model or field semantics; fetch/resolve links; broaden supported structured-data formats; persist module artifacts; or add semantic interpretation.
- **Never:** Execute scripts, access the network, call an LLM/external AI service, invent page content or relationships, silently drop failed pages, or claim extracted markup is factually verified.

## Success Criteria

1. Every `IngestedPage` yields exactly one structure result in the same position, including failed pages and pages with upstream errors.
2. Each result preserves the exact page ID, source relationships, Fetch status/attempt/error data, and upstream ingestion errors.
3. Title, heading structure, links, supported structured data, and observable controls are represented in normalized form with source order where applicable.
4. Extraction is deterministic for the same HTML and does not emit a full DOM or body-text copy.
5. A page-local extraction issue does not prevent unrelated pages from being processed.
6. No input HTML or upstream record is modified; no URL is requested and no script is executed.
7. Tests run without a browser, network, third-party model, or LLM.
8. Dependency choices, if any, are made only after the documented library-fit review and human review.

## Out of Scope for This Module

Language detection, tokenization, lemmatization, lexical/keyword metrics, fact interpretation, cross-document comparisons, semantic judgments, full DOM serialization, network fetching, and final report writing belong to other capabilities or are excluded from Analyze V1.

## Resolved Contract Decisions

1. Headings form an ordered outline tree; each starts a section, and skipped levels attach to the nearest preceding lower-level heading (or root). Section summaries contain only the approved block observations, never section body text.
2. Structured-data output supports JSON-LD, Microdata, and RDFa as described above; extraction is observational, not semantic validation.
3. Block observations are limited to paragraphs, ordered/unordered lists, tables, blockquotes, figures/images, video, audio, and iframes. They retain document order and section association where available.
4. Control labels are resolved only from explicit/nested labels and same-document ARIA references; retain raw label-related attributes as evidence.
5. No third-party parser or structured-data dependency is selected. Implementation uses the Python 3.12 standard-library `html.parser` and `json` APIs, checked against their official documentation: https://docs.python.org/3.12/library/html.parser.html and https://docs.python.org/3.12/library/json.html. Any later third-party dependency proposal remains gated on completion and human review of library-evidence Tasks 1–8 in the existing plan.
