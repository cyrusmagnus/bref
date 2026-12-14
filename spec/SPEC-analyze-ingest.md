# Spec: `analyze-ingest` — Analyze V1 module

Status: proposed
Capability: `analyze-ingest` in `spec/capability-map.md`
Release: one Analyze V1 containing every capability in the approved map; this module boundary does not represent a separate product release.

## Objective

Load an explicit Fetch `fetch.json` and the HTML files it references, validate their relationship, and provide the next Analyze modules with a stable, source-linked input model. Preserve the Fetch outcome and provenance for every page, including failed pages. A page-local missing or unreadable HTML file must not discard other pages.

This module performs ingestion only. It does not parse HTML structure, calculate text metrics, interpret meaning, or call a neural network.

## Tech Stack

- Python 3.12+, `uv`, the existing Typer CLI, JSON and UTF-8 HTML.
- Reuse the current Fetch manifest contract: top-level `input`, `pages`, and `summary`; each page carries `url`, `final_url`, `html_path`, `sources`, `status`, `attempts`, and `error`.
- No new third-party dependency is assumed for ingestion. Any library considered for the full Analyze V1 must first have its official documentation reviewed and its concrete role, added value, language support, limitations, and dependency cost recorded during planning. The contextual library pool is the candidate set to evaluate, not an instruction to install every package.
- The CLI does not call an LLM or external AI service. “Asynchronous” execution in the release means bounded local concurrency for independent pages/modules; the mechanism will be selected for the workload, not assumed to require `asyncio`.

## Commands

Target Analyze V1 command contract:

```text
uv run python -m bref analyze --input reports/<query>/fetch.json
uv run python -m bref analyze --help
uv run pytest tests/test_analyze_ingest.py -q
uv run pytest -q
```

`--input` is an explicit Fetch manifest path. Full Analyze V1 artifacts are written under `reports/<query>/analysis/`; `analyze-ingest` itself supplies records to the pipeline and does not write a competing report or modify Fetch artifacts.

## Project Structure

```text
src/bref/analyze/ingest.py       → Fetch manifest validation and page/HTML ingestion
src/bref/analyze/models.py       → Shared source/page input records, if needed by the module boundary
src/bref/                        → Analyze CLI orchestration
 tests/test_analyze_ingest.py    → Offline manifest and HTML-ingestion tests
reports/<query>/analysis/        → Full Analyze V1 output, created by the export module
```

The input HTML remains in `data/html/`; `serp.json`, `fetch.json`, and HTML are read-only inputs to Analyze.

## Code Style and Input Model

Use typed, immutable records at module boundaries, preserve source fields rather than reconstructing them, and represent page-local ingestion errors as data. Page identity is deterministic for the exact source URL and stable across reruns; the proposed identifier is `page_` plus the full SHA-256 digest of that URL.

```python
@dataclass(frozen=True)
class IngestedPage:
    page_id: str
    url: str
    final_url: str | None
    html_path: str | None
    html: str | None
    sources: tuple[SerpSource, ...]
    fetch_status: str
    fetch_attempts: int
    fetch_error: str | None
    ingest_error: str | None
```

A failed Fetch page remains represented with its original status and provenance; it has no fabricated HTML. A successful Fetch page with an unavailable or unreadable HTML file is retained with a page-local ingestion error.

## Testing Strategy

All automated tests are offline and use temporary manifests and HTML fixtures. Tests cover:

- Valid Fetch manifest loading and preservation of every source/query/cluster/rank relationship.
- Stable page IDs for the same exact URL and different IDs for different exact URL strings.
- Successful HTML loading without altering the source file or Fetch manifest.
- Failed Fetch records retained without attempting to read nonexistent HTML.
- Missing/unreadable HTML recorded as a page-local error while other pages remain available.
- Invalid manifest shape rejected before pipeline work; unsafe paths rejected before file reads.
- Input files remain unchanged.

Verification: `uv run pytest tests/test_analyze_ingest.py -q` and, after full Analyze integration, `uv run pytest -q`.

## Boundaries

- **Always:** Require an explicit Fetch manifest; preserve original page and SERP provenance; keep page-level failures isolated; treat SERP, Fetch, and HTML files as read-only; produce no content interpretation; use only local file inputs.
- **Ask first:** Change the Fetch manifest contract, page-ID algorithm, path-resolution rule, report layout, add a dependency, or change which source relationships are retained.
- **Never:** Modify or delete `serp.json`, `fetch.json`, or source HTML; fetch URLs or follow links; call an LLM or external AI API; discard failed-page records; fabricate content, provenance, or missing ranks.

## Success Criteria

1. `analyze --input <fetch.json>` loads the manifest explicitly and does not depend on implicit state from a previous CLI command.
2. Each unique Fetch page is represented once, with a deterministic ID, Fetch status/attempt/error data, and all original source relationships intact.
3. Successful page HTML is read from the manifest path and made available unchanged to downstream modules.
4. Fetch failures and page-local file errors are recorded without preventing ingestion of unrelated pages.
5. Malformed manifests and HTML paths resolving outside `data/html/` are rejected before unsafe reads.
6. Analyze leaves the SERP JSON, Fetch manifest, and source HTML byte-for-byte unchanged.
7. No external AI call or new third-party dependency is required by this ingestion module.
8. Tests for the module pass without network access or a browser.

## Out of Scope for This Module

These capabilities remain part of the same Analyze V1 release, owned by other modules in the approved map: DOM/structure extraction, language and lexical analysis, fact candidates, corpus comparisons, and final artifact export. LLM interpretation and content-brief generation are outside the Python CLI and outside this Analyze V1 scope.

## Resolved Design Decisions

1. **HTML path resolution:** Resolve the manifest's project-root-relative `html_path` from the repository working directory, matching Fetch V1, which writes `data/html/` relative to the current project root. Analyze must reject paths whose resolved target is outside `data/html/`, including symlink escapes. The command is run from the project root.
2. **Stable page ID:** Use `page_` plus the full lowercase SHA-256 digest of the exact source URL. This matches Fetch's exact-URL deduplication semantics, is deterministic across runs, uses only the standard library, and avoids adding an ID dependency.
