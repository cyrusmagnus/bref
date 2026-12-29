import importlib
import json

from typer.testing import CliRunner

import bref


def test_cli_does_not_shadow_analyze_package():
    assert hasattr(bref.analyze, "__path__")
    assert importlib.import_module("bref.analyze.export")


def test_analyze_cli_flag_overrides_report_mode_from_config(tmp_path, monkeypatch):
    config = tmp_path / "bref.yml"
    config.write_text("analysis:\n  report_mode: ai\n", encoding="utf-8")
    manifest = tmp_path / "fetch.json"
    manifest.write_text("{}", encoding="utf-8")
    captured = {}

    def fake_run_analysis(*args, **kwargs):
        captured.update(kwargs)
        return tmp_path / "analysis" / "analysis.json"

    monkeypatch.setattr(bref, "run_analysis", fake_run_analysis)
    result = CliRunner().invoke(
        bref.app,
        [
            "analyze", "--input", str(manifest), "--config", str(config),
            "--report-mode", "full",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["report_mode"] == "full"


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

    result = CliRunner().invoke(
        bref.app,
        ["analyze", "--input", str(manifest), "--include-cooccurrences"],
    )

    assert result.exit_code == 0, result.output
    assert "AI-ready report" in result.output
    assert "Co-occurrences skipped in AI report mode" in result.output
    ai_report = report_dir / "ai-report"
    assert (ai_report / "analysis.json").exists()
    assert (ai_report / "README.md").exists()
    assert list((ai_report / "research" / "pages").glob("*.md"))
    assert not (ai_report / "corpus.json").exists()
    assert not (report_dir / "analysis").exists()
