"""Deterministic local baseline for the Analyze pipeline (no network access)."""

from __future__ import annotations

import argparse
import json
import platform
import tempfile
import time
import tracemalloc
from pathlib import Path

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


def run(page_count: int, block_count: int) -> dict[str, object]:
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
        started = time.perf_counter()
        output_manifest = run_analysis(manifest_path, root)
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
    args = parser.parse_args()
    if args.pages < 1 or args.blocks < 1:
        parser.error("--pages and --blocks must be positive")
    print(json.dumps(run(args.pages, args.blocks), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
