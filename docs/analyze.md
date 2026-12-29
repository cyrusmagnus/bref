# Analyze stage

Analyze turns an existing Fetch manifest and local rendered HTML into source-linked evidence. It does not retrieve pages, access Serper.dev, call an LLM, or generate article recommendations. It is safe to rerun after Fetch; each Analyze run reads the local files again.

## Inputs and run directory

```bash
uv run bref analyze --input reports/my-research/fetch.json
```

`--input` must be the explicit `fetch.json` emitted by Fetch. Each manifest page refers to a file under `data/html/`; run from the project directory that contains that directory. Analyze reads and analyzes pages one at a time. Page IDs are stable hashes of source URLs; query, cluster, GEO, language, and rank provenance is retained from the manifest.

An individual page may be skipped if its HTML is missing or a page-level operation fails. The report records skipped pages and operation status while continuing with other pages. Invalid manifests, invalid configuration, or publication failures are top-level errors and exit nonzero.

## Report mode

The default is `ai`. It can be set in YAML or overridden on the command line:

```yaml
analysis:
  report_mode: ai # ai | full
```

```bash
uv run bref analyze --input reports/my-research/fetch.json --config config.yml
uv run bref analyze --input reports/my-research/fetch.json --report-mode full
```

When both the YAML value and `--report-mode` are present, the CLI option wins.

| Mode | Default output | What it publishes |
|---|---|---|
| `ai` | `reports/my-research/ai-report/` | Curated source/evidence handoff; no full corpus or raw keyness/co-occurrence datasets. |
| `full` | `reports/my-research/analysis/` plus `ai-report/` | Full artifact profile and a separate curated packet. |

`--output PATH` changes the selected output directory. In `ai` mode it changes the packet destination. In `full` mode it changes the detailed-report destination, but the AI packet stays beside `fetch.json`. Do not set full-report output to the same directory as the AI packet.

### AI packet

The packet is designed to give a separate model enough primary evidence to write a brief or draft without passing it every raw statistic:

- `README.md` explains scope and interpretation limits.
- `research/competitors.jsonl` indexes page ID, source/final URL, title, language, extraction state, and basic counts.
- `research/pages/*.md` contains extracted visible text and provenance metadata; it is not raw HTML.
- `research/structured_pages/*.md` gives readable headings and canonical fragment structure.
- `facts.jsonl` and `research/evidence/` contain observed, source-linked candidates for review, not verified claims.
- `research/keyphrases.jsonl` contains linked YAKE phrase candidates, filtered to at most 20 unique candidates per page when available. They are not required keywords.
- `research/keyphrase_status.jsonl` and `research/analysis_status.json` show method availability and coverage.
- `research/topic_signals.jsonl` contains query relevance, the top 10 main-content sections per page/query, and up to 20 distinctive terms per page.
- `statistics/overlaps.jsonl` contains exact/fuzzy text-overlap observations.

The packet does not contain `corpus.json`, `statistics/keyness.jsonl`, or raw co-occurrence rows. The selected keyness signals in `topic_signals.jsonl` are still relative to this analyzed corpus, not the web or Google ranking system.

For an LLM handoff, use the listed top-level artifacts and the source Markdown directories. `analysis.json` is an integrity manifest, and `.generations/` is the exporter's internal immutable snapshot; neither is needed as model context. The AI-mode snapshot contains only the curated packet, not full-report data.

### Full report

Full mode preserves the detailed machine-readable analysis. Key files include:

- `pages.jsonl`, `structure.jsonl`, `sections.jsonl`, and `fragments.jsonl`: page records, extracted structure, and canonical text sections/fragments.
- `language.jsonl`, `facts.jsonl`, and `corpus.json`: lexical/query analysis, observed fact candidates, and corpus-level statistics.
- `statistics/keyness.jsonl` and `statistics/overlaps.jsonl`: complete keyness and overlap records.
- `research/overview.md`, `research/summary.json`, `research/corpus_summary.json`, and `research/data_index.json`: deterministic summaries and data contracts.
- `research/competitors.jsonl`, `research/evidence/*.jsonl`, `research/keyphrases.jsonl`, and status files: provenance-oriented research views.
- `research/pages/*.md`, `research/structured_pages/*.md`, and `research/page_index.json`: readable source views and JSONL offset index.

The exact file list and its `record_count`, size, SHA-256, and storage path are recorded in `analysis.json`. Artifacts are stored in `.generations/<id>/`; flat artifact paths are compatibility copies. Generations are immutable and retained so existing readers can continue using their manifest. Remove old generations only after confirming they are no longer in use.

## Co-occurrence cost control

Full publication does **not** enable the expensive token-pair calculation by itself. By default, co-occurrences are skipped in both report modes. To compute them, use:

```bash
uv run bref analyze --input reports/my-research/fetch.json \
  --report-mode full --include-cooccurrences
```

AI mode always skips co-occurrence computation, even if `--include-cooccurrences` is passed; the command prints a progress notice. `--skip-cooccurrences` is a legacy opt-out and takes precedence if both flags are supplied. This is deliberate: token-pair output can be very large and time-consuming, while the curated AI packet does not include that raw matrix.

## Interpretation rules

- Keep `page_id` and URL with claims; follow the source page before drafting.
- Fact and evidence records are observations/candidates, not verified facts. Confirm prices, dates, claims, and market applicability at the source.
- SERP GEO/language metadata and the detected page language can differ.
- TF-IDF, BM25, keyness, YAKE, and overlap similarity are descriptive/heuristic values. None is a Google ranking score, proof of quality, proof of authorship, or proof of semantic equivalence.
- The extracted visible text is not the original HTML. Fetch HTML remains under `data/html/` and is not copied into the reports.

For exact CLI options and pipeline behavior, see [CLI reference](cli.md).