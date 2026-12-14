# Spec: `analyze` — Analyze V1 orchestration

Status: implemented locally, without Docker
Capability: `analyze` in `spec/capability-map.md`

## Objective and command

Run the local analysis modules over an existing Fetch manifest and publish their actual results. This stage never fetches pages, starts a browser, calls an LLM, or modifies the input manifest/HTML.

```text
bref analyze --input reports/<query>/fetch.json [--output reports/<query>/analysis]
```

If `--output` is omitted, use `<fetch-manifest-parent>/analysis`.

## Pipeline

1. `analyze-ingest` reads the explicit Fetch manifest and local `data/html/` files.
2. `analyze-structure` runs per page, followed by `analyze-language`; `analyze-facts` consumes detected language for locale-aware date spans.
3. `analyze-corpus` aggregates structure/fact/query coverage plus language-grouped term/lemma statistics, n-grams, collocations, query relevance, keyness, and exact cross-page overlap.
4. `analyze-export` writes the JSON/JSONL artifacts and manifest.

A failed or unreadable page remains in results; successful pages continue. An invalid manifest or export error exits nonzero. Unsupported languages remain represented with explicit statuses and no fabricated metrics.

## Constraints

- `lingua-language-detector==2.2.0` and `simplemma==2.0.0` provide local language detection and supported-language tokenization/lemmatization; corpus formulas and export use the standard library.
- No Docker/container, runtime network, browser, model downloads, or AI service. Lingua language models and Simplemma dictionaries are installed with the Python environment.
- Source HTML and Fetch/SERP artifacts are read-only.

## Verification

`uv run pytest tests/test_analyze_runner.py tests/test_analyze_cli.py -q` and `uv run pytest -q`.
