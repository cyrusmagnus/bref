"""Write stable, provenance-preserving Analyze JSON and JSONL artifacts."""

import json
import os
import tempfile
from collections.abc import Sequence
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

from bref.analyze.facts import FactsPage
from bref.analyze.structure import StructurePage

_ARTIFACT_NAMES = ("pages.jsonl", "structure.jsonl", "facts.jsonl")


def export_analysis(
    output_dir: str | os.PathLike[str],
    structures: Sequence[StructurePage],
    facts: Sequence[FactsPage],
) -> Path:
    """Export completed structure and fact analyses; return the manifest path."""
    _validate_pages(structures, facts)

    page_rows = [
        {
            "page_id": fact.page_id,
            "url": fact.url,
            "final_url": fact.final_url,
            "sources": fact.sources,
            "fetch_status": fact.fetch_status,
            "fetch_attempts": fact.fetch_attempts,
            "fetch_error": fact.fetch_error,
            "ingest_error": fact.ingest_error,
            "title": structure.title,
            "declared_language": structure.declared_language,
            "analysis_status": fact.analysis_status,
            "structure_extraction_errors": structure.extraction_errors,
            "fact_extraction_errors": fact.extraction_errors,
        }
        for structure, fact in zip(structures, facts, strict=True)
    ]
    structure_rows = [
        {
            "page_id": page.page_id,
            "title": page.title,
            "declared_language": page.declared_language,
            "headings": page.headings,
            "block_counts": page.block_counts,
            "blocks": page.blocks,
            "links": page.links,
            "structured_data": page.structured_data,
            "controls": page.controls,
            "extraction_errors": page.extraction_errors,
        }
        for page in structures
    ]
    fact_rows = [
        {
            "page_id": page.page_id,
            "url": page.url,
            "final_url": page.final_url,
            "sources": page.sources,
            "analysis_status": page.analysis_status,
            "candidate": candidate,
        }
        for page in facts
        for candidate in page.candidates
    ]

    payloads = {
        "pages.jsonl": _jsonl(page_rows),
        "structure.jsonl": _jsonl(structure_rows),
        "facts.jsonl": _jsonl(fact_rows),
    }
    manifest = {
        "schema_version": 1,
        "page_count": len(structures),
        "artifacts": [
            {"filename": filename, "record_count": len(rows)}
            for filename, rows in zip(_ARTIFACT_NAMES, (page_rows, structure_rows, fact_rows), strict=True)
        ],
    }
    payloads["analysis.json"] = _json_bytes(manifest)

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    temporary_files: dict[str, Path] = {}
    try:
        for filename, payload in payloads.items():
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{filename}.", suffix=".tmp", dir=directory
            )
            temporary_path = Path(temporary_name)
            temporary_files[filename] = temporary_path
            with os.fdopen(descriptor, "wb") as temporary_file:
                temporary_file.write(payload)

        manifest_path = directory / "analysis.json"
        try:
            manifest_path.unlink()
        except FileNotFoundError:
            pass
        for filename in _ARTIFACT_NAMES:
            os.replace(temporary_files[filename], directory / filename)
        os.replace(temporary_files["analysis.json"], manifest_path)
    finally:
        for temporary_path in temporary_files.values():
            try:
                temporary_path.unlink()
            except OSError:
                pass

    return directory / "analysis.json"


def _validate_pages(
    structures: Sequence[StructurePage], facts: Sequence[FactsPage]
) -> None:
    structure_ids = tuple(page.page_id for page in structures)
    fact_ids = tuple(page.page_id for page in facts)
    if len(set(structure_ids)) != len(structure_ids) or len(set(fact_ids)) != len(fact_ids):
        raise ValueError("Analysis pages must have unique page IDs.")
    if structure_ids != fact_ids:
        raise ValueError("Structure and facts must have the same page IDs in the same order.")


def _jsonl(records: Sequence[object]) -> bytes:
    return b"".join(_json_bytes(record) for record in records)


def _json_bytes(value: object) -> bytes:
    return (
        json.dumps(
            _to_json_value(value),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def _to_json_value(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _to_json_value(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, dict):
        return {key: _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_json_value(item) for item in value]
    return value
