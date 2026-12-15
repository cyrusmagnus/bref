# Analyze memory optimization

## Implementation

- Fetch-manifest ingestion retains page metadata, but the runner reads and analyzes each source HTML file one at a time.
- Co-occurrence pair indices are generated lazily. Co-occurrence aggregates flush in bounded batches to a disposable SQLite database; the default batch threshold is 2,000 distinct pair keys. The result sequence remains disk-backed through corpus JSON export. Scratch SQLite journaling and synchronous writes are disabled because this database is temporary, unpublished, and rebuildable.
- Large lexical-statistic result collections spill after 20,000 rows to temporary pickle streams. Small results remain tuples. Corpus JSON writes spilled sequences one record at a time.
- Export page/structure/section/fragment rows are generators. Exact and fuzzy overlap records are emitted to JSONL without creating a combined output tuple/list.
- `CorpusAnalysis.close()` releases temporary result stores. The runner calls it in `finally`, including when publication fails.

## Fixed local benchmark

Command: `uv run python benchmarks/analyze_iteration2.py --pages 10 --blocks 10 --cooccurrence-spill-threshold <threshold>`

Environment: Python 3.12.16, Windows 11, 10 generated pages × 10 blocks, 41,300 source HTML bytes. Both runs used the same code and generated the same 192,900,751 artifact bytes (385,789,697 physical output bytes).

| Co-occurrence batch threshold | Elapsed | Peak RSS | Peak USS | Peak Python tracemalloc |
|---:|---:|---:|---:|---:|
| 20,000 | 100.745 s | 492,982,272 B | 451,436,544 B | 235,940,347 B |
| 2,000 (default) | 205.373 s | 253,833,216 B | 207,966,208 B | 75,247,444 B |

At the lower threshold, sampled process RSS fell 48.5%, USS 53.9%, and traced Python peak 68.1%; artifact bytes remained equal (192,900,751 bytes, 385,789,697 physical output bytes). The trade-off is 2.04× elapsed time for this workload. RSS/USS are sampled every 100 ms by optional benchmark instrumentation; short-lived peaks between samples may be missed. `psutil` is a development dependency, not an application runtime dependency.

## Limits

The full page-level documents, structures, facts, and language/token inputs remain available during analysis because later corpus and research stages consume them. This is not a hard process-memory cap. Temporary-disk exhaustion raises an error before publication; final artifacts remain the source of truth. The benchmark threshold can be varied to measure the RAM/time trade-off on target workloads.
