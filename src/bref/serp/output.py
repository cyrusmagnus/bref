import json
import re
import shutil
from pathlib import Path

from bref.serp.config import SerpConfig

_MARKER = ".bref-report-owner"
_MARKER_VALUE = "bref-serp-report-v1"


def write_report(
    config: SerpConfig,
    report: dict[str, object],
    project_root: Path,
) -> Path:
    root = project_root.resolve()
    requested = config.output or Path("reports") / _safe_name(config.queries[0].text)
    candidate = requested if requested.is_absolute() else root / requested
    if candidate.is_symlink():
        raise ValueError("Refusing to overwrite a symlink report directory.")
    target = candidate.resolve()
    if target == root or not target.is_relative_to(root):
        raise ValueError("Report output must be a directory inside the project.")

    marker = target / _MARKER
    if target.exists():
        if not target.is_dir() or marker.is_symlink() or not marker.is_file():
            raise ValueError(f"{target} is not a Bref report directory; refusing to overwrite it.")
        if marker.read_text(encoding="utf-8") != _MARKER_VALUE:
            raise ValueError(f"{target} is not a Bref report directory; refusing to overwrite it.")
        shutil.rmtree(target)

    target.mkdir(parents=True)
    (target / _MARKER).write_text(_MARKER_VALUE, encoding="utf-8")
    with (target / "serp.json").open("w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    return target


def _safe_name(value: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_").lower()[:80]
    if not name or name.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        return f"report-{name}" if name else "report"
    return name
