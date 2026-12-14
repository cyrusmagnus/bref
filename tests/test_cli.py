import json
import subprocess
import sys

from typer.testing import CliRunner

import bref


def test_top_level_help_lists_serp_command():
    result = subprocess.run(
        [sys.executable, "-m", "bref", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "serp" in result.stdout


def test_serp_command_runs_with_injected_search_client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    config = tmp_path / "config.yml"
    config.write_text(
        """\
article: Coffee
output: reports/test
num_results: 1
clusters:
  - id: buying
    queries:
      - text: espresso
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        bref,
        "search_serper_api",
        lambda params: {"organic": [{"position": 1, "link": "https://example.com"}]}
    )

    result = CliRunner().invoke(bref.app, ["serp", "--config", str(config)])

    assert result.exit_code == 0
    report = json.loads((tmp_path / "reports/test/serp.json").read_text(encoding="utf-8"))
    assert report["serper_requests"] == 1
    assert report["searches"][0]["results"][0]["link"] == "https://example.com"


def test_serp_command_reports_missing_key_without_exposing_secrets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    config = tmp_path / "config.yml"
    config.write_text(
        """\
article: Coffee
clusters:
  - id: buying
    queries:
      - text: espresso
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(bref.app, ["serp", "--config", str(config)])

    assert result.exit_code == 1
    assert "SERPER_API_KEY is not set" in result.output


def test_serp_help_works_without_api_key():
    result = subprocess.run(
        [sys.executable, "-m", "bref", "serp", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "--config" in result.stdout
