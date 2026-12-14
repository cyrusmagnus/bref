# bref

Local-first CLI for Google SERP collection, rendered-page fetching, and competitor-content analysis. The workflow runs without Docker.

## Requirements

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)
- Google Chrome for the Fetch stage
- A Serper.dev API key in the `SERPER_API_KEY` environment variable for SERP collection

Install dependencies with `uv sync`.

## Run the pipeline

Configure queries in `config.example.yml` (or a copy of it), then run:

```sh
uv run bref serp --config config.example.yml --output reports/my-research
uv run bref fetch --input reports/my-research/serp.json --config config.example.yml
uv run bref analyze --input reports/my-research/fetch.json
```

Fetch writes its manifest beside the SERP input and stores page HTML under `data/html/`. Analyze reads only these local files and writes version-8 JSON/JSONL results to `reports/my-research/analysis/`.

Analyze uses a shared canonical text extraction for page language and fact analysis. `pages.jsonl` includes full extracted text and fragment-coverage metrics; `sections.jsonl` and `fragments.jsonl` preserve section links, stable IDs, offsets, zones, and atomic/container relationships. Token, query, and fact evidence link back to canonical Unicode-codepoint spans. `structure.jsonl` includes tables, nested lists, media attributes, source-separated metadata, and contextual links; link domain extraction uses the bundled Public Suffix List offline. `corpus.json` includes cluster/GEO/language/zone corpora, surface/lemma statistics, section relevance, and bounded-window co-occurrences.

The `research/` subdirectory contains deterministic summaries, evidence-only commercial/authorship/GEO-AEO views, and per-page Markdown files with checksummed, verbatim canonical text. `research/page_index.json` maps page IDs to byte offsets in JSONL records. `analysis.json` is published last and points to an immutable `.generations/<id>/` snapshot via each artifact's `storage_path`; flat artifact paths remain compatibility copies. Generations are retained and consume additional disk space; remove old generations only when no reader still uses their manifest. `statistics/keyness.jsonl` holds page-vs-corpus keyness; `statistics/overlaps.jsonl` contains exact normalized atomic-fragment duplicates and method-tagged RapidFuzz near-duplicate candidates. `research/keyphrases.jsonl` exports YAKE phrase candidates with exact KWIC occurrence IDs, while `research/keyphrase_status.jsonl` makes unsupported languages explicit. These are heuristic evidence candidates, not verified or semantic conclusions. Unsupported lemmatization does not disable tokenization. Chinese, Japanese, Korean, and Thai use language-specific local word segmenters; other unsupported unspaced scripts retain an explicitly labeled grapheme fallback. Analysis remains sequential; a short benchmark comparing 1 vs 2 workers did not show a benefit, so parallelism was not added.

Run the test suite with `uv run pytest -q`.
