import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any

from bref.fetch.input import SerpSource


@dataclass(frozen=True)
class IngestedPage:
    page_id: str
    url: str
    final_url: str | None
    html_path: str
    html: str | None
    sources: tuple[SerpSource, ...]
    fetch_status: str
    fetch_attempts: int
    fetch_error: str | None
    ingest_error: str | None


def ingest_fetch_manifest(
    manifest_path: Path, project_root: Path, *, include_html: bool = True
) -> list[IngestedPage]:
    try:
        document = json.loads(manifest_path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot read Fetch manifest: {type(error).__name__}.") from None

    if (
        not isinstance(document, dict)
        or not isinstance(document.get("input"), str)
        or not isinstance(document.get("pages"), list)
        or not isinstance(document.get("summary"), dict)
    ):
        raise ValueError("Fetch manifest must contain input, pages, and summary fields.")

    records = []
    for index, page in enumerate(document["pages"], start=1):
        if not isinstance(page, dict):
            raise ValueError(f"Fetch page {index} must be a mapping.")
        url = _required_text(page, "url", index)
        final_url = _optional_text(page.get("final_url"), "final_url", index)
        html_path = _required_text(page, "html_path", index)
        html_target = _resolve_html_path(project_root, html_path)
        sources = _parse_sources(page.get("sources"), index)
        status = page.get("status")
        attempts = page.get("attempts")
        error = _optional_text(page.get("error"), "error", index)
        if not isinstance(status, str) or status not in {"success", "failed"}:
            raise ValueError(f"Fetch page {index} has an invalid status.")
        if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 1:
            raise ValueError(f"Fetch page {index} has an invalid attempts count.")

        html = None
        ingest_error = None
        if status == "success" and include_html:
            try:
                html = html_target.read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError) as read_error:
                ingest_error = type(read_error).__name__

        records.append(
            IngestedPage(
                page_id=f"page_{hashlib.sha256(url.encode('utf-8')).hexdigest()}",
                url=url,
                final_url=final_url,
                html_path=html_path,
                html=html,
                sources=sources,
                fetch_status=status,
                fetch_attempts=attempts,
                fetch_error=error,
                ingest_error=ingest_error,
            )
        )
    return records


def load_page_html(page: IngestedPage, project_root: Path) -> IngestedPage:
    """Load one page's source HTML without retaining other pages' HTML."""
    if page.fetch_status != "success":
        return page
    try:
        html = _resolve_html_path(project_root, page.html_path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return replace(page, html=None, ingest_error=type(error).__name__)
    return replace(page, html=html, ingest_error=None)


def _resolve_html_path(project_root: Path, relative_path: str) -> Path:
    path = PurePosixPath(relative_path)
    if (
        path.is_absolute()
        or path.parts[:2] != ("data", "html")
        or len(path.parts) != 3
        or any(part in {".", ".."} for part in path.parts)
        or "\\" in relative_path
    ):
        raise ValueError("HTML path must be a filename under data/html/.")

    root = project_root.resolve()
    html_root = (root / "data" / "html").resolve()
    target = root.joinpath(*path.parts).resolve()
    if not html_root.is_relative_to(root) or not target.is_relative_to(html_root):
        raise ValueError("HTML path must resolve inside data/html/.")
    return target


def _parse_sources(value: Any, page_index: int) -> tuple[SerpSource, ...]:
    if not isinstance(value, list):
        raise ValueError(f"Fetch page {page_index} sources must be a list.")

    sources = []
    for source_index, source in enumerate(value, start=1):
        if not isinstance(source, dict):
            raise ValueError(f"Fetch page {page_index} source {source_index} must be a mapping.")
        cluster_id = _required_text(source, "cluster_id", page_index)
        query = _required_text(source, "query", page_index)
        geo = _optional_text(source.get("geo"), "geo", page_index)
        language = _optional_text(source.get("language"), "language", page_index)
        serp_page = _optional_int(source.get("serp_page"), "serp_page", page_index)
        serp_rank = _optional_int(source.get("serp_rank"), "serp_rank", page_index)
        sources.append(SerpSource(cluster_id, query, geo, language, serp_page, serp_rank))
    return tuple(sources)


def _required_text(value: dict[str, Any], key: str, page_index: int) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item or item != item.strip():
        raise ValueError(f"Fetch page {page_index} requires a valid {key}.")
    return item


def _optional_text(value: Any, key: str, page_index: int) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"Fetch page {page_index} has an invalid {key}.")
    return value


def _optional_int(value: Any, key: str, page_index: int) -> int | None:
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise ValueError(f"Fetch page {page_index} has an invalid {key}.")
    return value
