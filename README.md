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

Fetch writes its manifest beside the SERP input and stores page HTML under `data/html/`. Analyze writes JSON/JSONL evidence to `reports/my-research/analysis/`.

Run the test suite with `uv run pytest -q`.
