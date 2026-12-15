import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from bref.analyze.ingest import ingest_fetch_manifest, load_page_html


def _page(
    *,
    url="https://example.com/",
    html_path="data/html/page.html",
    status="success",
    attempts=1,
    error=None,
    sources=None,
):
    return {
        "url": url,
        "final_url": url if status == "success" else None,
        "html_path": html_path,
        "sources": sources or [
            {
                "cluster_id": "cluster-a",
                "query": "example query",
                "geo": "pl",
                "language": "pl",
                "serp_page": 1,
                "serp_rank": 3,
            }
        ],
        "status": status,
        "attempts": attempts,
        "error": error,
    }


def _write_manifest(tmp_path: Path, pages: list[dict]) -> Path:
    report_dir = tmp_path / "reports" / "example"
    report_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = report_dir / "fetch.json"
    manifest_path.write_text(
        json.dumps({"input": "serp.json", "pages": pages, "summary": {"total": len(pages)}}),
        encoding="utf-8",
    )
    return manifest_path


def test_loads_html_and_preserves_fetch_provenance_without_modifying_inputs(tmp_path):
    url = "https://example.com/article"
    page = _page(url=url, html_path="data/html/article.html")
    manifest_path = _write_manifest(tmp_path, [page])
    html_path = tmp_path / "data" / "html" / "article.html"
    html_path.parent.mkdir(parents=True)
    html = "<html>\r\n<body>Zażółć</body>\r\n</html>"
    html_path.write_bytes(html.encode("utf-8"))
    original_manifest = manifest_path.read_bytes()
    original_html = html_path.read_bytes()

    records = ingest_fetch_manifest(manifest_path, tmp_path)

    assert len(records) == 1
    record = records[0]
    assert record.page_id == "page_" + hashlib.sha256(url.encode("utf-8")).hexdigest()
    assert record.url == url
    assert record.final_url == url
    assert record.html_path == "data/html/article.html"
    assert record.html == html
    assert [asdict(source) for source in record.sources] == page["sources"]
    assert record.fetch_status == "success"
    assert record.fetch_attempts == 1
    assert record.fetch_error is None
    assert record.ingest_error is None
    assert manifest_path.read_bytes() == original_manifest
    assert html_path.read_bytes() == original_html


def test_can_ingest_metadata_without_loading_html_and_load_one_page_on_demand(tmp_path):
    page = _page(url="https://example.com/lazy", html_path="data/html/lazy.html")
    manifest_path = _write_manifest(tmp_path, [page])
    html_path = tmp_path / "data" / "html" / "lazy.html"
    html_path.parent.mkdir(parents=True)
    html_path.write_text("<html>lazy content</html>", encoding="utf-8")

    records = ingest_fetch_manifest(manifest_path, tmp_path, include_html=False)

    assert records[0].html is None
    assert records[0].ingest_error is None
    loaded = load_page_html(records[0], tmp_path)
    assert loaded.html == "<html>lazy content</html>"
    assert records[0].html is None


def test_retains_failed_fetch_record_without_reading_html(tmp_path):
    failed = _page(
        url="https://timeout.example/",
        html_path="data/html/missing.html",
        status="failed",
        attempts=5,
        error="TimeoutException",
    )
    manifest_path = _write_manifest(tmp_path, [failed])

    records = ingest_fetch_manifest(manifest_path, tmp_path)

    assert len(records) == 1
    record = records[0]
    assert record.url == failed["url"]
    assert record.html is None
    assert record.fetch_status == "failed"
    assert record.fetch_attempts == 5
    assert record.fetch_error == "TimeoutException"
    assert record.ingest_error is None
    assert len(record.sources) == 1


def test_missing_html_is_page_local_and_does_not_discard_other_pages(tmp_path):
    missing = _page(url="https://missing.example/", html_path="data/html/missing.html")
    available = _page(url="https://available.example/", html_path="data/html/available.html")
    manifest_path = _write_manifest(tmp_path, [missing, available])
    html_path = tmp_path / "data" / "html" / "available.html"
    html_path.parent.mkdir(parents=True)
    html_path.write_text("<html>available</html>", encoding="utf-8")

    records = ingest_fetch_manifest(manifest_path, tmp_path)

    assert len(records) == 2
    assert records[0].html is None
    assert records[0].ingest_error
    assert records[1].html == "<html>available</html>"
    assert records[1].ingest_error is None


def test_page_ids_are_stable_for_same_url_and_distinct_for_different_urls(tmp_path):
    first_url = "https://example.com/a"
    second_url = "https://example.com/a?variant=2"
    pages = [
        _page(url=first_url, html_path="data/html/a.html"),
        _page(url=second_url, html_path="data/html/b.html"),
    ]
    manifest_path = _write_manifest(tmp_path, pages)
    html_dir = tmp_path / "data" / "html"
    html_dir.mkdir(parents=True)
    (html_dir / "a.html").write_text("a", encoding="utf-8")
    (html_dir / "b.html").write_text("b", encoding="utf-8")

    first_run = ingest_fetch_manifest(manifest_path, tmp_path)
    second_run = ingest_fetch_manifest(manifest_path, tmp_path)

    assert [record.page_id for record in first_run] == [record.page_id for record in second_run]
    assert first_run[0].page_id != first_run[1].page_id


def test_rejects_malformed_manifest_before_ingestion(tmp_path):
    manifest_path = _write_manifest(tmp_path, [])
    manifest_path.write_text('{"input":"serp.json","pages":"not-a-list","summary":{}}', encoding="utf-8")

    with pytest.raises(ValueError, match="pages"):
        ingest_fetch_manifest(manifest_path, tmp_path)


def test_rejects_non_string_fetch_status(tmp_path):
    page = _page()
    page["status"] = []
    manifest_path = _write_manifest(tmp_path, [page])

    with pytest.raises(ValueError, match="status"):
        ingest_fetch_manifest(manifest_path, tmp_path)


def test_rejects_html_path_traversal(tmp_path):
    manifest_path = _write_manifest(
        tmp_path,
        [_page(html_path="data/html/../../outside.html")],
    )

    with pytest.raises(ValueError, match="HTML path"):
        ingest_fetch_manifest(manifest_path, tmp_path)


def test_rejects_symlink_escape_from_html_directory(tmp_path):
    html_dir = tmp_path / "data" / "html"
    html_dir.mkdir(parents=True)
    outside_path = tmp_path / "outside.html"
    outside_path.write_text("outside", encoding="utf-8")
    link_path = html_dir / "escape.html"
    try:
        link_path.symlink_to(outside_path)
    except (NotImplementedError, OSError) as error:
        pytest.skip(f"Symlinks are unavailable: {error}")
    manifest_path = _write_manifest(tmp_path, [_page(html_path="data/html/escape.html")])

    with pytest.raises(ValueError, match="HTML path"):
        ingest_fetch_manifest(manifest_path, tmp_path)
