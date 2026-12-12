# SERP stage

## Setup

Install the project environment and dependencies:

```powershell
uv sync
```

Set `SERPAPI_API_KEY` in the process environment or in a private `.env` file. Do not commit the key. To load `.env` for one run:

```powershell
uv run --env-file .env python -m bref serp --config config.test.yml
```

The command sends one request to SerpApi per configured query. It does not retry failed requests. On success, the JSON artifact is written to the configured output directory or `reports/<safe-first-query>/serp.json`.

## Configuration

See `config.example.yml` for a multi-query example. `config.test.yml` is a one-query sample for `gry casino` with Poland geography, Polish language, and 30 results.

Configuration fields override conflicting CLI options and emit a warning. CLI values fill only settings omitted from YAML:

```powershell
uv run python -m bref serp --config config.test.yml --location Poland --hl pl --num 30
```

The artifact includes the article name, actual SerpApi request count, and one entry per query with its cluster, query, location, language, requested result count, and the raw organic result objects.

If a request fails, the command exits nonzero and does not write a partial report. Existing generated report folders are replaced on a successful run. For safety, an existing folder is replaced only if it has Bref's report ownership marker; unrelated folders are left untouched.
