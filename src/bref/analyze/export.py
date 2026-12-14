"""Write stable, provenance-preserving Analyze JSON and JSONL artifacts."""

import hashlib
import json
import os
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Any

from bref.analyze.corpus import CorpusAnalysis
from bref.analyze.document import CanonicalDocument
from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage
from bref.analyze.overlap import exact_fragment_overlaps
from bref.analyze.research import build_research_artifacts
from bref.analyze.status import overall_analysis_status
from bref.analyze.structure import StructurePage

_ARTIFACT_NAMES = (
    "pages.jsonl", "structure.jsonl", "sections.jsonl", "fragments.jsonl",
    "language.jsonl", "facts.jsonl", "corpus.json",
    "statistics/keyness.jsonl", "statistics/overlaps.jsonl",
    "research/overview.md", "research/summary.json", "research/competitors.jsonl",
    "research/corpus_summary.json", "research/data_index.json",
)


def export_analysis(
    output_dir: str | os.PathLike[str],
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage],
    facts: Sequence[FactsPage],
    corpus: CorpusAnalysis,
    documents: Sequence[CanonicalDocument],
) -> Path:
    """Export completed page analyses and corpus observations."""
    _validate_pages(structures, languages, facts, corpus)
    document_ids = tuple(document.page_id for document in documents)
    if len(set(document_ids)) != len(document_ids) or document_ids != corpus.page_ids:
        raise ValueError("Canonical documents must have unique page IDs in the same order.")
    documents_by_id = {document.page_id: document for document in documents}

    page_rows = [
        {
            "page_id": fact.page_id,
            "url": fact.url,
            "final_url": fact.final_url,
            "sources": fact.sources,
            "full_text": documents_by_id[fact.page_id].text if fact.page_id in documents_by_id else None,
            "fetch_status": fact.fetch_status,
            "fetch_attempts": fact.fetch_attempts,
            "fetch_error": fact.fetch_error,
            "ingest_error": fact.ingest_error,
            "title": structure.title,
            "meta_description": structure.meta_description,
            "declared_language": structure.declared_language,
            "language_code": language.language_code,
            "language_status": language.language_status,
            "language_method": language.language_method,
            "language_confidence": language.language_confidence,
            "language_analysis_status": language.analysis_status,
            "fact_analysis_status": fact.analysis_status,
            "fact_operation_statuses": fact.operation_statuses,
            "analysis_status": overall_analysis_status(structure, language, fact),
            "structure_extraction_errors": structure.extraction_errors,
            "fact_extraction_errors": fact.extraction_errors,
        }
        for structure, language, fact in zip(structures, languages, facts, strict=True)
    ]
    structure_rows = [
        {
            "page_id": page.page_id,
            "title": page.title,
            "meta_description": page.meta_description,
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
    section_rows = [
        section
        for document in documents
        for section in document.sections
    ]
    fragment_rows = [
        fragment
        for document in documents
        for fragment in document.fragments
    ]
    fact_row_count = sum(len(page.candidates) for page in facts)
    overlaps = exact_fragment_overlaps(tuple(documents))
    research = build_research_artifacts(
        tuple(structures), tuple(languages), tuple(facts), corpus, tuple(documents)
    )
    records: dict[str, tuple[Iterable[object], int, str]] = {
        "pages.jsonl": (page_rows, len(page_rows), "jsonl"),
        "structure.jsonl": (structure_rows, len(structure_rows), "jsonl"),
        "sections.jsonl": (section_rows, len(section_rows), "jsonl"),
        "fragments.jsonl": (fragment_rows, len(fragment_rows), "jsonl"),
        "language.jsonl": (languages, len(languages), "jsonl"),
        "facts.jsonl": (
            (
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
            ),
            fact_row_count,
            "jsonl",
        ),
        "corpus.json": ((replace(corpus, keyness=()),), 1, "json"),
        "statistics/keyness.jsonl": (corpus.keyness, len(corpus.keyness), "jsonl"),
        "statistics/overlaps.jsonl": (overlaps, len(overlaps), "jsonl"),
    }

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    temporary_files: dict[str, Path] = {}
    artifact_rows = []
    try:
        for filename, value in research.items():
            record_count = len(value) if isinstance(value, list) else 1
            format_name = "jsonl" if filename.endswith(".jsonl") else "markdown" if filename.endswith(".md") else "json"
            records[filename] = (value if isinstance(value, list) else (value,), record_count, format_name)

        for filename in _ARTIFACT_NAMES:
            items, record_count, format_name = records[filename]
            temporary_directory = directory / Path(filename).parent
            temporary_directory.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{Path(filename).name}.", suffix=".tmp", dir=temporary_directory
            )
            temporary_path = Path(temporary_name)
            temporary_files[filename] = temporary_path
            with os.fdopen(descriptor, "wb") as temporary_file:
                if format_name == "jsonl":
                    written_count = _write_jsonl(temporary_file, items)
                elif format_name == "json":
                    written_count = _write_json(temporary_file, next(iter(items)))
                else:
                    written_count = _write_text(temporary_file, next(iter(items)))
            if written_count != record_count:
                raise ValueError(f"Unexpected record count while writing {filename}.")
            artifact_rows.append(
                {
                    "filename": filename,
                    "format": format_name,
                    "record_count": record_count,
                    "size_bytes": temporary_path.stat().st_size,
                    "sha256": _sha256(temporary_path),
                }
            )

        manifest = {
            "schema_version": 7,
            "page_count": len(structures),
            "artifacts": artifact_rows,
        }
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".analysis.json.", suffix=".tmp", dir=directory
        )
        temporary_path = Path(temporary_name)
        temporary_files["analysis.json"] = temporary_path
        with os.fdopen(descriptor, "wb") as temporary_file:
            _write_json(temporary_file, manifest)

        manifest_path = directory / "analysis.json"
        try:
            manifest_path.unlink()
        except FileNotFoundError:
            pass
        for filename in _ARTIFACT_NAMES:
            destination = directory / filename
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary_files[filename], destination)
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


def _write_text(file, value: str) -> int:
    file.write(value.encode("utf-8"))
    return 1


def _write_jsonl(file, records: Iterable[object]) -> int:
    count = 0
    for record in records:
        _write_json(file, record)
        count += 1
    return count


def _write_json(file, value: object) -> int:
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
        default=_json_default,
    )
    for chunk in encoder.iterencode(value):
        file.write(chunk.encode("utf-8"))
    file.write(b"\n")
    return 1


def _json_default(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: getattr(value, field.name) for field in fields(value)}
    if isinstance(value, Mapping):
        return dict(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
