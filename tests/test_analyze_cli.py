import importlib
import json

from typer.testing import CliRunner

import bref


def test_cli_does_not_shadow_analyze_package():
    assert hasattr(bref.analyze, "__path__")
    assert importlib.import_module("bref.analyze.export")


def test_analyze_command_runs_without_container_and_writes_default_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    html_dir = tmp_path / "data" / "html"
    html_dir.mkdir(parents=True)
    (html_dir / "page.html").write_text(
        "<html lang='pl'><body><h1>Casino bonus</h1></body></html>", encoding="utf-8"
    )
    report_dir = tmp_path / "reports" / "sample"
    report_dir.mkdir(parents=True)
    manifest = report_dir / "fetch.json"
    manifest.write_text(json.dumps({
        "input": "serp.json", "summary": {"total": 1},
        "pages": [{
            "url": "https://example.com/", "final_url": None,
            "html_path": "data/html/page.html", "sources": [],
            "status": "success", "attempts": 1, "error": None,
        }],
    }), encoding="utf-8")

    result = CliRunner().invoke(bref.app, ["analyze", "--input", str(manifest)])

    assert result.exit_code == 0, result.output
    assert "analysis.json" in result.output
    assert (report_dir / "analysis" / "analysis.json").exists()
