"""Deterministic local baseline for the Analyze pipeline (no network access)."""

from __future__ import annotations

import argparse
import functools
import json
import platform
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path

try:
    import psutil
except ImportError:
    psutil = None

import bref.analyze.corpus as corpus_module
import bref.analyze.runner as runner_module
from bref.analyze.runner import run_analysis


def _fixture_page(index: int, block_count: int) -> str:
    blocks = []
    for block in range(block_count):
        blocks.extend((
            f"<h2>Section {block + 1}</h2>",
            (
                f"<p>Competitor {index} offers 20% savings on product {block + 1}. "
                "Read the complete guide and compare our services.</p>"
            ),
            f"<ul><li>Feature {block + 1}</li><li>Support {index + 1}</li></ul>",
            (
                f"<table><tr><th>Plan</th><th>Price</th></tr>"
                f"<tr><td>Basic {block + 1}</td><td>$20</td></tr></table>"
            ),
            f'<a href="/section/{block + 1}">Section link</a>',
            (
                f'<figure><img src="/assets/{block + 1}.webp" alt="Product {block + 1}">'
                f"<figcaption>Product caption {block + 1}</figcaption></figure>"
            ),
        ))
    return (
        "<!doctype html><html lang='en'><head><title>Baseline competitor</title>"
        "<meta name='description' content='Deterministic local analysis fixture'>"
        "</head><body><main><h1>Competitor research</h1>"
        + "".join(blocks)
        + "</main></body></html>"
    )


class _MemorySampler:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self.peak_rss_bytes: int | None = None
        self.peak_uss_bytes: int | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self):
        if psutil is not None:
            self._process = psutil.Process()
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()
        return self

    def _sample(self) -> None:
        while not self._stop.is_set():
            try:
                self._record()
            except psutil.Error:
                pass
            self._stop.wait(0.1)

    def _record(self) -> None:
        memory = self._process.memory_info()
        self.peak_rss_bytes = max(self.peak_rss_bytes or 0, memory.rss)
        try:
            uss = self._process.memory_full_info().uss
        except (AttributeError, psutil.Error):
            return
        self.peak_uss_bytes = max(self.peak_uss_bytes or 0, uss)

    def __exit__(self, *_exc_info) -> None:
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
            self._record()


def run(
    page_count: int,
    block_count: int,
    cooccurrence_spill_threshold: int = 2_000,
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="bref-analyze-baseline-") as temporary:
        root = Path(temporary)
        html_dir = root / "data" / "html"
        html_dir.mkdir(parents=True)
        pages = []
        html_bytes = 0
        for index in range(page_count):
            relative = Path("data") / "html" / f"page-{index:04}.html"
            content = _fixture_page(index, block_count).encode("utf-8")
            (root / relative).write_bytes(content)
            html_bytes += len(content)
            pages.append({
                "url": f"https://site-{index}.example.com/",
                "final_url": f"https://site-{index}.example.com/",
                "html_path": relative.as_posix(),
                "sources": [{
                    "cluster_id": "baseline",
                    "query": "competitor research",
                    "geo": "us",
                    "language": "en",
                    "serp_page": 1,
                    "serp_rank": index + 1,
                }],
                "status": "success",
                "attempts": 1,
                "error": None,
            })
        manifest_path = root / "fetch.json"
        manifest_path.write_text(
            json.dumps({"input": "baseline", "pages": pages, "summary": {"total": page_count}}),
            encoding="utf-8",
        )
        tracemalloc.start()
        stage_memory = {}
        process = psutil.Process() if psutil is not None else None

        def record_stage(name: str) -> None:
            current, _peak = tracemalloc.get_traced_memory()
            row = stage_memory.setdefault(name, {
                "tracemalloc_current_bytes": 0,
                "rss_bytes": 0,
                "uss_bytes": 0,
            })
            row["tracemalloc_current_bytes"] = max(row["tracemalloc_current_bytes"], current)
            if process is not None:
                try:
                    row["rss_bytes"] = max(row["rss_bytes"], process.memory_info().rss)
                    row["uss_bytes"] = max(row["uss_bytes"], process.memory_full_info().uss)
                except psutil.Error:
                    pass

        instrumented = []

        def instrument(module, name: str) -> None:
            original = getattr(module, name)
            instrumented.append((module, name, original))

            @functools.wraps(original)
            def measured(*args, **kwargs):
                if module is corpus_module and name == "_cooccurrences":
                    kwargs.setdefault("spill_threshold", cooccurrence_spill_threshold)
                result = original(*args, **kwargs)
                record_stage(name)
                return result

            setattr(module, name, measured)

        for name in ("build_document", "extract_structure", "analyze_language", "analyze_facts", "analyze_corpus", "export_analysis"):
            instrument(runner_module, name)
        for name in ("_lexical_aggregates", "_composite_lexical_metrics", "_scoped_corpora", "_section_relevance", "_cooccurrences"):
            instrument(corpus_module, name)

        started = time.perf_counter()
        try:
            with _MemorySampler() as memory:
                output_manifest = run_analysis(manifest_path, root)
        finally:
            for module, name, original in reversed(instrumented):
                setattr(module, name, original)
        elapsed = time.perf_counter() - started
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        output_dir = output_manifest.parent
        published_manifest = json.loads(output_manifest.read_text(encoding="utf-8"))
        artifact_sizes = {
            item["filename"]: item["size_bytes"] for item in published_manifest["artifacts"]
        }
        artifact_sizes["analysis.json"] = output_manifest.stat().st_size
        physical_files = [path for path in output_dir.rglob("*") if path.is_file()]
        return {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pages": page_count,
            "blocks_per_page": block_count,
            "html_bytes": html_bytes,
            "elapsed_seconds": round(elapsed, 3),
            "python_peak_tracemalloc_bytes": peak_bytes,
            "process_peak_rss_bytes": memory.peak_rss_bytes,
            "process_peak_uss_bytes": memory.peak_uss_bytes,
            "rss_measurement": "psutil" if psutil is not None else "unavailable",
            "stage_memory": stage_memory,
            "artifact_bytes": sum(artifact_sizes.values()),
            "artifact_file_count": len(artifact_sizes),
            "artifact_bytes_by_name": artifact_sizes,
            "physical_output_bytes": sum(path.stat().st_size for path in physical_files),
            "physical_output_file_count": len(physical_files),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=20)
    parser.add_argument("--blocks", type=int, default=30)
    parser.add_argument("--cooccurrence-spill-threshold", type=int, default=2_000)
    args = parser.parse_args()
    if args.pages < 1 or args.blocks < 1 or args.cooccurrence_spill_threshold < 1:
        parser.error("--pages, --blocks, and --cooccurrence-spill-threshold must be positive")
    print(json.dumps(
        run(args.pages, args.blocks, args.cooccurrence_spill_threshold),
        indent=2,
        sort_keys=True,
    ))


if __name__ == "__main__":
    main()
