"""Configuration for Analyze report publication."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

ReportMode = Literal["ai", "full"]


@dataclass(frozen=True)
class AnalysisConfig:
    report_mode: ReportMode = "ai"


def load_analysis_config(
    path: Path | None = None,
    cli_report_mode: str | None = None,
) -> AnalysisConfig:
    raw: object = {}
    if path is not None:
        with path.open(encoding="utf-8") as file:
            raw = yaml.safe_load(file)
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Configuration must be a YAML mapping.")

    configured = raw.get("analysis", {})
    if not isinstance(configured, dict):
        raise ValueError("analysis must be a YAML mapping.")

    value = cli_report_mode if cli_report_mode is not None else configured.get("report_mode", "ai")
    if not isinstance(value, str) or value not in ("ai", "full"):
        raise ValueError("analysis.report_mode must be 'ai' or 'full'.")
    return AnalysisConfig(report_mode=value)
