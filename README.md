# bref

`bref` is a local-first CLI for collecting Google organic search results, fetching competitor pages, and preparing source-linked evidence for a later human or AI analysis. It is a data collection and analysis tool: it does **not** call an LLM, invent recommendations, or decide what an article should say. The pipeline runs without Docker.

## Requirements

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)
- Google Chrome for the Fetch stage
- A Serper.dev API key for the SERP stage (`SERPER_API_KEY`; `SERPAPI_API_KEY` is a compatibility fallback)

Install the project environment:

```bash
uv sync
```

Keep API credentials out of version control. You can export the variable in your shell or keep it in a private `.env` file and use `uv run --env-file .env ...`.

## Quick start

Copy `config.example.yml` to a private working config and edit the article, GEO/language, clusters, and queries. The sample config's report output is commented out, so this command's `--output` is used:

```bash
uv run --env-file .env bref serp --config config.yml --output reports/my-research
uv run bref fetch --input reports/my-research/serp.json --config config.yml
uv run bref analyze --input reports/my-research/fetch.json
```

Analyze defaults to **AI mode** and writes `reports/my-research/ai-report/`. To also publish the detailed analysis files:

```bash
uv run bref analyze --input reports/my-research/fetch.json \
  --config config.yml --report-mode full
```

Co-occurrence computation is expensive and remains opt-in, even in full mode:

```bash
uv run bref analyze --input reports/my-research/fetch.json \
  --report-mode full --include-cooccurrences
```

The `serp`, `fetch`, and `analyze` stages consume explicit files; they do not depend on implicit state from a previous command. You can inspect the executable help at any time:

```bash
uv run bref --help
uv run bref serp --help
uv run bref fetch --help
uv run bref analyze --help
```

## How data flows

```text
config.yml ──serp──> serp.json ──fetch──> fetch.json + data/html/*.html ──analyze──> ai-report/
                                                                              └──────> analysis/ (full mode)
```

| Stage | What it does | Network / local requirements | Output |
|---|---|---|---|
| `serp` | Queries Google organic results through Serper.dev, including configured clusters and queries. | HTTPS request to Serper.dev; API key required. | `serp.json` in the selected report directory. |
| `fetch` | Opens result URLs in headless Chrome and saves the browser's current DOM. | Chrome and network access from the browser. | `fetch.json` beside `serp.json`; HTML under project `data/html/`. |
| `analyze` | Reads the Fetch manifest and local HTML, extracts structure/text, and calculates lexical, evidence, and corpus observations. | Local files only; no network or AI provider. | Curated `ai-report/` by default; `analysis/` plus `ai-report/` in full mode. |

Run from the project directory used for Fetch so relative HTML paths resolve under that project's `data/html/`. HTML is not embedded in `fetch.json` or copied into Analyze report folders.

## Configuration and defaults

`config.example.yml` is the canonical starter file. The primary fields are:

```yaml
article: "Choosing a home espresso machine"
geo: "us"                 # Google country code, optional
language: "en"             # Google interface language, optional
num_results: 30             # target results per query
# output: reports/my-research

fetch:
  workers: 2
  attempts: 5

analysis:
  report_mode: ai           # ai (default) or full

clusters:
  - id: buying-guide
    queries:
      - text: "best home espresso machine"
      - text: "espresso machine buying guide"
        geo: "ca"           # optional per-query override
        language: "en"
```

For SERP and Fetch, YAML values take precedence over conflicting CLI options; Bref warns and ignores the conflicting option. CLI options fill YAML values that are absent. For Analyze, `--report-mode` deliberately overrides `analysis.report_mode`; if both are omitted, Analyze uses `ai`.

The SERP stage requests up to ten results per Serper.dev call and paginates to the requested result count (30 results normally means three page requests per query). Fetch defaults to two concurrent browser workers, five total attempts per unique URL, and a 30-second navigation timeout per attempt.

## Report modes

### `ai` — default

`ai-report/` is the separate handoff packet for a downstream model or editor. It includes a README, page/source indexes, extracted competitor text and structure, observed fact/evidence candidates, linked phrase candidates, query/section relevance, and selected distinctive terms. Each claim can remain attached to a page ID and URL.

It intentionally omits the full `corpus.json`, complete keyness file, and raw co-occurrence rows. Phrase and topic signals are candidates, not instructions or conclusions. For an LLM handoff, use the listed packet files; `analysis.json` is integrity metadata and `.generations/` is an internal immutable snapshot, not extra model context.

### `full`

Full mode writes the detailed artifacts under `analysis/` and also creates the separate `ai-report/` packet. It retains machine-readable page, structure, section, fragment, language, facts, corpus, keyness, overlap, evidence, and research-summary datasets. `analysis.json` is published last and records artifact paths, record counts, sizes, and SHA-256 checksums. Artifacts are stored in content-addressed `.generations/<id>/` directories; flat paths are compatibility copies. Old generations are retained and consume disk space.

Full mode selects the **publication profile**, not every expensive computation. Co-occurrences are skipped unless `--include-cooccurrences` is explicitly supplied. AI mode skips them even if that flag is passed.

For the exact file list, option precedence, exit behavior, and troubleshooting, see [CLI reference](docs/cli.md) and [Analyze stage](docs/analyze.md). Stage-specific guides: [SERP](docs/serp.md) and [Fetch](docs/fetch.md).

## Data and interpretation boundaries

- SERP query text is sent to Serper.dev. Fetch loads competitor URLs in Chrome. Analyze itself stays local and does not send source content anywhere.
- Fetch deduplicates exact URLs within one run but preserves all query/cluster/rank relationships. Failed pages are recorded; other pages continue.
- Analyze preserves source URLs, page IDs, canonical spans, section/fragment references, and operation statuses where available.
- Facts and evidence are observed candidates, not verified claims. Confirm dates, prices, currencies, location, authorship, and commercial claims against the source.
- BM25, keyness, YAKE phrases, and overlap similarity are descriptive or heuristic signals—not Google rankings, web-wide truth, or proof of semantic equivalence.
- Extracted visible text is not raw HTML. Language and GEO metadata may differ between a query and a page.

## Development checks

Run a focused test while changing one stage, or the full suite when the change warrants it:

```bash
uv run pytest -q
uv run ruff check .
```
