# SERP stage

See the [complete CLI reference](cli.md) for all commands, configuration precedence, and output paths.

## Setup

Install dependencies with `uv sync`. Set a Serper.dev key in `SERPER_API_KEY`; `SERPAPI_API_KEY` is also accepted as a compatibility fallback. Keep `.env` private and uncommitted. To load it for one command:

```powershell
uv run --env-file .env python -m bref serp --config config.test.yml
```

The CLI sends HTTPS POSTs only to Serper.dev `/search`, with the key in `X-API-KEY` and parameters in the JSON body. `SERPER_API_KEY` is preferred; `SERPAPI_API_KEY` is accepted as a compatibility fallback. It requests up to 10 results per page and fetches enough pages to cover the requested rank range (`ceil(num_results/10)`; three pages for 30). These are pagination requests, not retries.

## Configuration

`config.test.yml` requests `gry casino` for Poland (`geo: pl`, Google `gl` parameter), Polish (`language: pl`), with 30 results. `config.example.yml` shows multiple clusters and queries.

```powershell
uv run python -m bref serp --config config.test.yml --location pl --hl pl --num 30
```

YAML values win over conflicting CLI flags and emit a warning. CLI values fill only settings omitted from YAML. `geo`/`--location` is a Google country code, while `language`/`--hl` is a language code.

On success, the CLI writes `serp.json` to the configured report folder or `reports/<safe-first-query>/`. It includes the article, actual page-request count (`serper_requests`), and each query's cluster, query, geo/language, requested count, page metadata, and organic results with both page-local and global rank. A failed request exits nonzero and does not produce a partial report. Existing generated reports are replaced only when the folder has Bref's ownership marker; unrelated folders are left untouched.
