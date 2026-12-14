# Spec: `analyze-export` — Analyze V1 module

Status: implemented (schema v8)
Capability: `analyze-export` in `spec/capability-map.md`

## Objective

Persist deterministic, provenance-preserving JSON/JSONL and Markdown evidence from completed Analyze modules. Export only data actually produced upstream. The exporter is local: no network, browser, LLM, or source-artifact mutation.

## Inputs and validation

Accept ordered `StructurePage`, `LanguagePage`, and `FactsPage` sequences plus `CorpusAnalysis` and canonical documents for the same unique page IDs. Validate before touching published output and preserve input order. The Analyze runner records only the source manifest basename, never an absolute path.

## Schema v8 artifacts

- `pages.jsonl`: one row per page, including provenance, Fetch/module status, full canonical visible text, fragment coverage, title, and language evidence.
- `structure.jsonl`: one row per page containing headings, blocks, contextual raw/resolved links, tables/cells/header references/spans, nested lists/items, structured data, controls with stable page-scoped IDs, source-separated metadata, media attributes/captions, and extraction errors.
- `sections.jsonl`, `fragments.jsonl`: stable section/fragment IDs, canonical Unicode-codepoint spans, zones, atomic/container status, and parent-child references. Atomic fragments form the tested non-overlapping cover of non-whitespace text.
- `language.jsonl`: one row per page with language/method/status, section metrics, lexical tokens and typed full source-token stream (words, numbers, punctuation, currency/symbols), frequencies, n-grams, exact/ordered/unordered query evidence, and bounded contexts. Canonical full text is not duplicated here.
- `facts.jsonl`: one record per observed candidate with raw bounded evidence and canonical source references. Candidates are not verified claims.
- `corpus.json`: coverage and descriptive page metrics; language-grouped TF/DF/IDF and TF-IDF; n-grams; query/section BM25; cluster/GEO/language/zone corpora with separate surface/lemma statistics; bounded sentence/block co-occurrences; collocations with token-span provenance; keyness; and lexical content overlaps.
- `statistics/keyness.jsonl`, `statistics/overlaps.jsonl`: large keyness and overlap records streamed separately. Overlaps contain exact normalized fragment duplicates and RapidFuzz fuzzy candidates, each labeled with method and thresholds.
- `research/keyphrases.jsonl`, `research/keyphrase_status.jsonl`: YAKE keyphrase candidates linked to exact token occurrence IDs and one explicit support/status record per page. Unsupported language stopword sets are not silently substituted.
- `research/overview.md`, `summary.json`, `competitors.jsonl`, `corpus_summary.json`, `data_index.json`, `page_index.json`: deterministic summaries, artifact contracts, and page-to-JSONL byte offsets.
- `research/pages/<stable-page-hash>.md`: per-page frontmatter plus dynamically fenced verbatim canonical text with code-point length and SHA-256.
- `research/evidence/{commercial,authorship,geo-aeo}.jsonl`: raw evidence views with source references only; no truth, quality, or semantic score is inferred.
- `analysis.json`: schema/page/status/completeness metadata, source-manifest basename, content-addressed generation ID/path, and each artifact's stable filename, immutable `storage_path`, format, record count, byte size, and SHA-256.

No raw HTML, full DOM, secrets, or inferred/verified claims are exported. Relative links are resolved locally only; no destination or asset is fetched. Registered-domain classification uses `tldextract` with suffix-list URLs disabled and its packaged Public Suffix List; the bundled list can become stale.

## Publication and filesystem safety

1. Validate inputs and write all artifacts into a hidden staging directory on the destination filesystem.
2. Compute SHA-256 checksums and a deterministic generation ID from artifact filenames, checksums, and sizes.
3. Atomically rename the complete staging directory into `.generations/<id>/` (or checksum-verify and reuse an identical existing generation).
4. Update flat artifact paths as compatibility aliases, then atomically replace `analysis.json` last.

New readers should follow `artifacts[].storage_path`; an old manifest continues to reference its immutable previous generation if alias replacement fails. Existing generations are retained so readers holding older manifests remain valid. They consume extra disk; remove only generations known to be unreferenced. Unrelated report files and source inputs are never changed.

JSON/JSONL is UTF-8, one JSON object per line, deterministic key ordering, and rejects non-finite numbers. Page-index offsets and lengths are bytes into the immutable JSONL artifact and are valid only while its manifest checksum matches.

## Verification

```text
uv run pytest tests/test_analyze_export.py -q
uv run pytest -q
uv run ruff check
```

Tests cover stable bytes, manifest hashes and status metadata, index offsets, generation retention/replacement, page Markdown fidelity, evidence views, and serialization/publication failures. All run offline.
