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

Fetch writes its manifest beside the SERP input and stores page HTML under `data/html/`. Analyze reads only these local files and writes version-7 JSON/JSONL results to `reports/my-research/analysis/`.

Analyze uses one shared text extraction for page language and fact analysis. `pages.jsonl` includes the full extracted text; `sections.jsonl` and `fragments.jsonl` preserve heading-linked content blocks, stable page-scoped IDs, text offsets, and observed structural zones. The `research/` subdirectory contains a deterministic overview, compact summary, competitor-page index, corpus summary, and data index. `corpus.json` provides corpus-relative lexical statistics; `statistics/keyness.jsonl` and `statistics/overlaps.jsonl` hold page-level keyness and exact normalized fragment duplicates. Token offsets declare their normalized section-text basis. Unsupported lemmatization does not disable tokenization: surface forms and lexical statistics are retained, and unavailable lemmas remain null.

Run the test suite with `uv run pytest -q`.
