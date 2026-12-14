"""Write stable, provenance-preserving Analyze JSON and JSONL artifacts."""

import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

from bref.analyze.corpus import CorpusAnalysis
from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage
from bref.analyze.structure import StructurePage

_ARTIFACT_NAMES = ("pages.jsonl", "structure.jsonl", "language.jsonl", "facts.jsonl", "corpus.json")


def export_analysis(
    output_dir: str | os.PathLike[str],
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage],
    facts: Sequence[FactsPage],
    corpus: CorpusAnalysis,
) -> Path:
    """Export completed page analyses and corpus observations."""
    _validate_pages(structures, languages, facts, corpus)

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
            "language_code": language.language_code,
            "language_status": language.language_status,
            "language_method": language.language_method,
            "language_confidence": language.language_confidence,
            "language_analysis_status": language.analysis_status,
            "fact_analysis_status": fact.analysis_status,
            "fact_operation_statuses": fact.operation_statuses,
            "analysis_status": fact.analysis_status,
            "structure_extraction_errors": structure.extraction_errors,
            "fact_extraction_errors": fact.extraction_errors,
        }
        for structure, language, fact in zip(structures, languages, facts, strict=True)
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
        "language.jsonl": _jsonl(languages),
        "facts.jsonl": _jsonl(fact_rows),
        "corpus.json": _json_bytes(corpus),
    }
    artifact_rows = (page_rows, structure_rows, languages, fact_rows, (corpus,))
    manifest = {
        "schema_version": 6,
        "page_count": len(structures),
        "artifacts": [
            {"filename": filename, "record_count": len(rows)}
            for filename, rows in zip(_ARTIFACT_NAMES, artifact_rows, strict=True)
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
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage],
    facts: Sequence[FactsPage],
    corpus: CorpusAnalysis,
) -> None:
    structure_ids = tuple(page.page_id for page in structures)
    language_ids = tuple(page.page_id for page in languages)
    fact_ids = tuple(page.page_id for page in facts)
    if any(len(set(page_ids)) != len(page_ids) for page_ids in (structure_ids, language_ids, fact_ids)):
        raise ValueError("Analysis pages must have unique page IDs.")
    if not structure_ids == language_ids == fact_ids == corpus.page_ids:
        raise ValueError("Structure, language, facts, and corpus must have the same page IDs in the same order.")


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
    if isinstance(value, Mapping):
        return {key: _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_json_value(item) for item in value]
    return value
