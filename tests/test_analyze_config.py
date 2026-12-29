import pytest

from bref.analyze.config import load_analysis_config


def test_analysis_report_mode_defaults_to_ai_and_cli_overrides_config(tmp_path):
    config_path = tmp_path / "bref.yml"
    config_path.write_text("analysis:\n  report_mode: full\n", encoding="utf-8")

    assert load_analysis_config().report_mode == "ai"
    assert load_analysis_config(config_path).report_mode == "full"
    assert load_analysis_config(config_path, "ai").report_mode == "ai"


def test_analysis_report_mode_rejects_unknown_values(tmp_path):
    config_path = tmp_path / "bref.yml"
    config_path.write_text("analysis:\n  report_mode: compact\n", encoding="utf-8")

    with pytest.raises(ValueError, match="report_mode"):
        load_analysis_config(config_path)
