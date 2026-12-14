import json
import tempfile
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path, PurePosixPath

from bref.fetch.runner import FetchResult


def write_fetch_report(
    input_path: Path,
    results: Iterable[FetchResult],
    project_root: Path,
) -> Path:
    root = project_root.resolve()
    serp_path = input_path.resolve()
    html_root = root / "data" / "html"
    html_root.mkdir(parents=True, exist_ok=True)
    resolved_html_root = html_root.resolve()
    if not resolved_html_root.is_relative_to(root):
        raise ValueError("HTML output must remain inside the project data/html directory.")

    pages = []
    result_list = list(results)
    for result in result_list:
        page = {
            "url": result.url,
            "final_url": result.final_url,
            "html_path": result.html_path,
            "sources": [asdict(source) for source in result.sources],
            "status": result.status,
            "attempts": result.attempts,
            "error": result.error,
        }
        if result.status == "success":
            if result.html is None:
                raise ValueError("Successful fetch result is missing HTML.")
            target = _html_target(root, result.html_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.resolve().is_relative_to(root):
                raise ValueError("HTML output must remain inside the project.")
            _atomic_write_text(target, result.html)
        pages.append(page)

    success_count = sum(result.status == "success" for result in result_list)
    manifest = {
        "input": serp_path.name,
        "pages": pages,
        "summary": {
            "total": len(result_list),
            "success": success_count,
            "failed": len(result_list) - success_count,
        },
    }
    manifest_path = serp_path.with_name("fetch.json")
    _atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest_path


def _html_target(project_root: Path, relative_path: str) -> Path:
    path = PurePosixPath(relative_path)
    if path.is_absolute() or path.parts[:2] != ("data", "html") or len(path.parts) != 3:
        raise ValueError("HTML path must be a filename under data/html/.")
    if any(part in {".", ".."} for part in path.parts) or "\\" in relative_path:
        raise ValueError("HTML path must not escape data/html/.")
    return project_root.joinpath(*path.parts)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            file.write(text)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
