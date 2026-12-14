import json

from typer.testing import CliRunner

import bref
from bref.fetch.runner import FetchResult


def test_top_level_help_lists_fetch_command():
    result = CliRunner().invoke(bref.app, ["--help"])

    assert result.exit_code == 0
    assert "fetch" in result.stdout


def test_fetch_help_does_not_require_api_key_or_browser():
    result = CliRunner().invoke(bref.app, ["fetch", "--help"])

    assert result.exit_code == 0
    assert "--input" in result.stdout
    assert "--config" in result.stdout


def test_fetch_command_writes_results_from_serp_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    input_path = tmp_path / "serp.json"
    input_path.write_text(
        json.dumps({"searches": [{"cluster_id": "c", "query": "q", "results": [{"link": "https://example.com"}]}]}),
        encoding="utf-8",
    )
    config_path = tmp_path / "config.yml"
    config_path.write_text("fetch:\n  workers: 1\n  attempts: 1\n", encoding="utf-8")
    monkeypatch.setattr(
        bref,
        "run_fetch",
        lambda jobs, settings: [
            FetchResult(jobs[0].url, jobs[0].html_path, jobs[0].sources, "success", 1, jobs[0].url, None, "<html></html>")
        ],
    )

    result = CliRunner().invoke(
        bref.app,
        ["fetch", "--input", str(input_path), "--config", str(config_path)],
    )

    assert result.exit_code == 0
    assert "Saved 1/1 page(s)" in result.stdout
    assert (tmp_path / "data/html").is_dir()
    assert (tmp_path / "fetch.json").exists()


def test_fetch_command_exits_nonzero_after_writing_partial_manifest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    input_path = tmp_path / "serp.json"
    input_path.write_text("{\"searches\": []}", encoding="utf-8")
    config_path = tmp_path / "config.yml"
    config_path.write_text("fetch: {}\n", encoding="utf-8")
    monkeypatch.setattr(
        bref,
        "run_fetch",
        lambda jobs, settings: [
            FetchResult("https://example.com", "data/html/example.html", [], "failed", 5, None, "TimeoutError", None)
        ],
    )

    result = CliRunner().invoke(
        bref.app,
        ["fetch", "--input", str(input_path), "--config", str(config_path)],
    )

    assert result.exit_code == 1
    assert (tmp_path / "fetch.json").exists()
    assert "failed" in (tmp_path / "fetch.json").read_text(encoding="utf-8")
