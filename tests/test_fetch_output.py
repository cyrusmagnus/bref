import json
from dataclasses import replace

import pytest

from bref.fetch.input import FetchJob, SerpSource
from bref.fetch.output import write_fetch_report
from bref.fetch.runner import FetchResult


def test_writes_html_and_manifest_without_replacing_serp_json(tmp_path):
    report_dir = tmp_path / "reports" / "coffee"
    report_dir.mkdir(parents=True)
    serp_path = report_dir / "serp.json"
    original_serp = '{"article":"Coffee","searches":[]}'
    serp_path.write_text(original_serp, encoding="utf-8")
    job = FetchJob(
        url="https://example.com",
        html_path="data/html/abc.html",
        sources=[SerpSource("buying", "espresso", "us", "en", 1, 2)],
    )
    results = [
        FetchResult(
            url=job.url,
            html_path=job.html_path,
            sources=job.sources,
            status="success",
            attempts=1,
            final_url="https://example.com/final",
            error=None,
            html="<html>rendered</html>",
        ),
        FetchResult(
            url="https://failed.example",
            html_path="data/html/failed.html",
            sources=[],
            status="failed",
            attempts=5,
            final_url=None,
            error="TimeoutError",
            html=None,
        ),
    ]

    manifest_path = write_fetch_report(serp_path, results, tmp_path)

    assert manifest_path == report_dir / "fetch.json"
    assert serp_path.read_text(encoding="utf-8") == original_serp
    assert (tmp_path / "data/html/abc.html").read_text(encoding="utf-8") == "<html>rendered</html>"
    assert not (tmp_path / "data/html/failed.html").exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["pages"][0]["final_url"] == "https://example.com/final"
    assert manifest["pages"][0]["sources"][0]["serp_rank"] == 2
    assert manifest["pages"][0]["html_path"] == "data/html/abc.html"
    assert manifest["pages"][1]["error"] == "TimeoutError"
    assert "html" not in manifest["pages"][0]
    assert manifest["summary"] == {"total": 2, "success": 1, "failed": 1}


def test_repeated_write_updates_html_and_manifest(tmp_path):
    input_path = tmp_path / "serp.json"
    input_path.write_text("{}", encoding="utf-8")
    result = FetchResult(
        url="https://example.com",
        html_path="data/html/example.html",
        sources=[],
        status="success",
        attempts=1,
        final_url="https://example.com",
        error=None,
        html="first",
    )

    write_fetch_report(input_path, [result], tmp_path)
    write_fetch_report(input_path, [replace(result, html="second")], tmp_path)

    assert (tmp_path / "data/html/example.html").read_text(encoding="utf-8") == "second"
    assert (tmp_path / "fetch.json").exists()


def test_rejects_html_path_outside_data_directory(tmp_path):
    input_path = tmp_path / "serp.json"
    input_path.write_text("{}", encoding="utf-8")
    result = FetchResult(
        url="https://example.com",
        html_path="data/html/../../outside.html",
        sources=[],
        status="success",
        attempts=1,
        final_url="https://example.com",
        error=None,
        html="<html></html>",
    )

    with pytest.raises(ValueError, match="HTML path"):
        write_fetch_report(input_path, [result], tmp_path)
