# CLI reference

`bref` is a local-first CLI for collecting Google organic search results, fetching the corresponding pages, and preparing source-linked analysis. It does **not** call an LLM or write recommendations. The output is evidence for a separate human or AI analysis step.

## Run commands

Use the installed project script (`uv run bref`) or the equivalent module form (`uv run python -m bref`). Run from the project directory so HTML paths resolve under that project's `data/html/` directory.

```text
bref [OPTIONS] COMMAND [ARGS]...

Commands:
  serp     Call Serper.dev and save organic search results.
  fetch    Load SERP URLs with headless Chrome and save HTML plus a manifest.
  analyze  Analyze the local HTML and publish an AI packet or full report.
```

```bash
uv run bref --help
uv run bref serp --help
uv run bref fetch --help
uv run bref analyze --help
```

Each stage takes an explicit input artifact; there is no implicit “last run” state:

```text
YAML config ──serp──> serp.json ──fetch──> fetch.json + data/html/*.html ──analyze──> ai-report/
                                                                              └──────> analysis/ (full mode)
```

| Stage | Network / external requirement | Input | Main output |
|---|---|---|---|
| `serp` | HTTPS request to Serper.dev; `SERPER_API_KEY` (or compatibility name `SERPAPI_API_KEY`) | YAML config | `serp.json` in the report directory |
| `fetch` | Local Chrome and SeleniumBase; network requests are made by Chrome | `serp.json` and YAML config | `fetch.json` beside `serp.json`; HTML under project `data/html/` |
| `analyze` | No network request; reads the manifest and local HTML only | `fetch.json` | `ai-report/` by default, or full artifacts plus `ai-report/` |

## Configuration and precedence

Start with `config.example.yml` and keep one YAML file per research project. A minimal shape is:

```yaml
article: "Choosing a home espresso machine"
geo: "us"                 # Google country code (gl); optional
language: "en"             # Google interface language (hl); optional
num_results: 30             # target organic positions per query
# output: reports/espresso-machine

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

`article`, at least one cluster, a non-empty cluster `id`, and at least one non-empty query per cluster are required for `serp`. Query-level `geo` and `language` override the corresponding top-level values.

Configuration precedence is intentionally different for the stages:

- **SERP and Fetch:** a YAML value wins over a conflicting CLI option; Bref prints a warning and ignores the CLI value. CLI values fill only YAML settings that are absent.
- **Analyze report mode:** `--report-mode` overrides `analysis.report_mode`. If neither is supplied, the mode is `ai`.
- **Analyze output path:** `--output` is a command-line destination; there is no Analyze output path in YAML.

Fetch defaults to two workers and five total attempts per unique URL. Analyze defaults to the `ai` report mode. Co-occurrences are not computed by default.

### Serper.dev key

Set `SERPER_API_KEY` in the environment. `SERPAPI_API_KEY` is accepted only as a compatibility fallback. Do not commit credentials. With a private `.env` file:

```bash
uv run --env-file .env bref serp --config config.yml
```

PowerShell alternative:

```powershell
$env:SERPER_API_KEY = "your-private-key"
uv run bref serp --config config.yml
```

## `serp`

```bash
uv run bref serp --config config.yml
uv run bref serp --config config.yml --location us --hl en --num 20
```

| Option | Required | Meaning |
|---|---:|---|
| `--config PATH` | Yes | YAML config containing the article and query clusters. |
| `--output PATH` | No | Report directory. A YAML `output` value takes precedence if present. Otherwise the default is `reports/<safe-first-query>/`. |
| `--location CODE` | No | Default Google country code (`gl`), e.g. `us` or `gb`; can be set in YAML as `geo`. |
| `--hl CODE` | No | Default Google interface language, e.g. `en` or `ru`; can be set in YAML as `language`. |
| `--num INTEGER` | No | Target result count per query; default 30. YAML `num_results` takes precedence. |

The Serper.dev endpoint returns up to ten organic results per request. Bref paginates far enough to cover the requested target count; `--num 30` normally requires three page requests per query. A request failure stops the SERP stage; it does not write a partial `serp.json`. Existing report directories are replaced only when they contain Bref's ownership marker. An unrelated directory is never overwritten.

## `fetch`

```bash
uv run bref fetch --input reports/espresso/serp.json --config config.yml
uv run bref fetch --input reports/espresso/serp.json --config config.yml --workers 1 --attempts 3
```

| Option | Required | Meaning |
|---|---:|---|
| `--input PATH` | Yes | Explicit `serp.json` input. |
| `--config PATH` | Yes | YAML file with `fetch.workers` and `fetch.attempts`. |
| `--workers INTEGER` | No | Concurrent headless Chrome sessions; default 2. |
| `--attempts INTEGER` | No | Total attempts per unique URL; default 5. |

Fetch deduplicates exact URLs within the run but preserves all cluster/query/GEO/language/rank relationships for each URL. Each browser navigation has a 30-second timeout. The HTML is the browser's current DOM; Fetch does not parse or summarize it.

Rendered HTML is saved under `data/html/` relative to the current project directory, with deterministic URL-hash filenames. `fetch.json` is written beside the supplied `serp.json`; it records source URLs, final URLs, HTML paths, source relationships, attempts, status, and an error type for failed pages. The input SERP file is not modified.

A failed page does not stop the remaining pages. Fetch writes the partial manifest after all pages finish and then exits with status 1 if any page failed. The manifest is still useful to Analyze, which can retain the successful pages.

## `analyze`

```bash
# Default: curated AI handoff, no raw corpus export
uv run bref analyze --input reports/espresso/fetch.json

# Same setting from YAML; command-line mode takes precedence
uv run bref analyze --input reports/espresso/fetch.json --config config.yml --report-mode ai

# Full artifact set plus the AI handoff
uv run bref analyze --input reports/espresso/fetch.json --report-mode full

# Explicitly request the expensive co-occurrence calculation in full mode
uv run bref analyze --input reports/espresso/fetch.json --report-mode full --include-cooccurrences
```

| Option | Required | Meaning |
|---|---:|---|
| `--input PATH` | Yes | Explicit Fetch manifest (`fetch.json`). The manifest's `html_path` values must resolve under project `data/html/`. |
| `--config PATH` | No | YAML file; Analyze reads `analysis.report_mode` from it. Without a file, mode defaults to `ai`. |
| `--report-mode ai\|full` | No | Overrides YAML. `ai` publishes the curated packet only. `full` publishes all analysis artifact types and also creates an AI packet. |
| `--output PATH` | No | In `ai` mode, the AI packet destination. In `full` mode, the full-report destination; the AI packet remains beside `fetch.json`. |
| `--include-cooccurrences` | No | Compute expensive token-pair statistics in `full` mode. Off by default. It is skipped in `ai` mode, with a progress message. |
| `--skip-cooccurrences` | No | Legacy opt-out. If supplied, co-occurrences remain skipped even if `--include-cooccurrences` is also supplied. |

Default destinations, when `fetch.json` is at `reports/espresso/fetch.json`:

```text
reports/espresso/
├── fetch.json
├── ai-report/                 # default mode
│   ├── README.md
│   ├── analysis.json          # artifact hashes, paths, counts, and integrity manifest
│   ├── research/pages/*.md
│   ├── research/structured_pages/*.md
│   └── ...                    # only curated AI-packet artifacts
└── analysis/                  # created in full mode
    ├── analysis.json
    ├── corpus.json
    ├── pages.jsonl
    └── ...                    # full artifact set
```

### AI packet contents

The packet is a deterministic handoff, not generated analysis or an article outline. It contains:

- `README.md`: scope, file guide, and interpretation limits.
- `research/competitors.jsonl`: page IDs, URLs, titles, language/status, and basic counts.
- `research/pages/*.md`: canonical extracted visible text with source metadata.
- `research/structured_pages/*.md`: readable headings and fragment structure.
- `facts.jsonl` and `research/evidence/*.jsonl`: observed candidates and source-linked commercial, authorship, GEO/AEO, and international-SEO evidence. Fact candidates are unverified.
- `research/keyphrases.jsonl`: linked YAKE phrase candidates, filtered to at most 20 unique phrases per page when available. They are not mandatory keywords.
- `research/keyphrase_status.jsonl`: compact per-page phrase-operation status.
- `research/topic_signals.jsonl`: lexical query relevance, up to 10 relevant main-content sections per page/query, and up to 20 distinctive keyness terms per page.
- `research/analysis_status.json`: operation coverage and limitations.
- `statistics/overlaps.jsonl`: exact and fuzzy text-overlap observations.

The packet omits `corpus.json`, `statistics/keyness.jsonl`, and all raw co-occurrence rows. It retains page IDs and URLs so the downstream model can attach every claim to a source. The raw HTML is not copied into the report.

### Full report contents

Full mode retains the AI packet's inputs and writes the detailed analysis artifacts, including page/structure/language/fact JSONL files, canonical sections and fragments, corpus statistics, query and section relevance, full keyness and overlap files, deterministic summaries, evidence views, keyphrase outputs/statuses, page indexes, and per-page source files. `analysis.json` is published last and records each artifact's checksum and storage path. Artifacts are stored in content-addressed `.generations/` directories; flat files are compatibility aliases. Old generations are retained and may use substantial disk space.

“Full” selects the full **publication profile**. It does not imply the co-occurrence job is enabled: use `--include-cooccurrences` to compute those rows. This avoids unexpectedly starting a long, disk-heavy calculation.

### Analyze behavior and interpretation

Analyze reads local files only. It does not fetch URLs, send content to a provider, call an LLM, or make SEO recommendations. A page-level parse/analysis failure is recorded in the report's skipped-page/status data and does not prevent other pages from being processed. Top-level input/export errors exit nonzero.

Keyness, BM25, query relevance, YAKE phrases, and overlap similarity are corpus-relative or heuristic observations. They are not Google rankings, web-wide facts, proof of authorship, or semantic equivalence. Prices, dates, and fact candidates must be checked against their source and target market.

## Exit status and troubleshooting

- **0:** the command completed and wrote its expected report.
- **1:** invalid input/configuration, missing key, Serper/browser failure, or another top-level error. Fetch also exits 1 after writing a partial manifest if one or more pages failed.
- If Fetch cannot start Chrome, install/use a supported local Chrome and retry Fetch; Analyze itself does not need Chrome.
- If Analyze reports missing HTML, run it from the project root used for Fetch or restore the referenced `data/html/` files.
- If SERP returns no output, confirm the key, network access to Serper.dev, and the YAML query configuration.

More stage-specific details: [SERP](serp.md), [Fetch](fetch.md), [Analyze](analyze.md).
