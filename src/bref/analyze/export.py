"""Write stable, provenance-preserving Analyze JSON and JSONL artifacts."""

import hashlib
import json
import os
import shutil
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import fields, is_dataclass, replace
from itertools import chain
from pathlib import Path
from typing import Any, Literal

from bref.analyze.corpus import CorpusAnalysis
from bref.analyze.document import CanonicalDocument
from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage
from bref.analyze.overlap import (
    iter_exact_fragment_overlaps,
    iter_fuzzy_fragment_overlaps,
)
from bref.analyze.research import build_research_artifacts
from bref.analyze.status import overall_analysis_status
from bref.analyze.structure import StructurePage

_ARTIFACT_NAMES = (
    "pages.jsonl", "structure.jsonl", "sections.jsonl", "fragments.jsonl",
    "language.jsonl", "facts.jsonl", "corpus.json",
    "statistics/keyness.jsonl", "statistics/overlaps.jsonl",
    "research/overview.md", "research/summary.json", "research/competitors.jsonl",
    "research/corpus_summary.json", "research/data_index.json", "research/page_index.json",
)
_AI_REPORT_NAMES = (
    "README.md", "facts.jsonl", "statistics/overlaps.jsonl",
    "research/competitors.jsonl", "research/analysis_status.json",
    "research/keyphrases.jsonl", "research/keyphrase_status.jsonl",
    "research/topic_signals.jsonl",
    "research/evidence/commercial.jsonl", "research/evidence/authorship.jsonl",
    "research/evidence/geo-aeo.jsonl", "research/evidence/international-seo.jsonl",
)


def export_analysis(
    output_dir: str | os.PathLike[str],
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage],
    facts: Sequence[FactsPage],
    corpus: CorpusAnalysis,
    documents: Sequence[CanonicalDocument],
    summary_limit: int = 50,
    source_manifest_name: str | None = None,
    skipped_pages: Sequence[Mapping[str, str]] = (),
    report_mode: Literal["ai", "full"] = "full",
    research_artifacts: Mapping[str, object] | None = None,
) -> Path:
    """Export either the AI-ready evidence packet or the full analysis."""
    _validate_pages(structures, languages, facts, corpus)
    document_ids = tuple(document.page_id for document in documents)
    if len(set(document_ids)) != len(document_ids) or document_ids != corpus.page_ids:
        raise ValueError("Canonical documents must have unique page IDs in the same order.")
    documents_by_id = {document.page_id: document for document in documents}

    page_rows = (
        {
            "page_id": fact.page_id,
            "url": fact.url,
            "final_url": fact.final_url,
            "sources": fact.sources,
            "full_text": documents_by_id[fact.page_id].text if fact.page_id in documents_by_id else None,
            "fragment_coverage": documents_by_id[fact.page_id].coverage if fact.page_id in documents_by_id else None,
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
    )
    structure_rows = (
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
            "tables": page.tables,
            "lists": page.lists,
            "metadata": page.metadata,
            "media": page.media,
            "extraction_errors": page.extraction_errors,
        }
        for page in structures
    )
    section_rows = (
        section
        for document in documents
        for section in document.sections
    )
    fragment_rows = (
        fragment
        for document in documents
        for fragment in document.fragments
    )
    section_row_count = sum(len(document.sections) for document in documents)
    fragment_row_count = sum(len(document.fragments) for document in documents)
    fact_row_count = sum(len(page.candidates) for page in facts)
    overlaps = chain(
        iter_exact_fragment_overlaps(documents),
        iter_fuzzy_fragment_overlaps(documents),
    )
    if report_mode not in ("ai", "full"):
        raise ValueError("report_mode must be 'ai' or 'full'.")
    research = research_artifacts or build_research_artifacts(
        tuple(structures), tuple(languages), tuple(facts), corpus, tuple(documents), summary_limit
    )
    artifact_names = (
        (*_AI_REPORT_NAMES, *_ai_markdown_names(research))
        if report_mode == "ai"
        else (*_ARTIFACT_NAMES, *sorted(set(research) - set(_ARTIFACT_NAMES)))
    )
    records: dict[str, tuple[Iterable[object], int | None, str]] = {
        "pages.jsonl": (page_rows, len(facts), "jsonl"),
        "structure.jsonl": (structure_rows, len(structures), "jsonl"),
        "sections.jsonl": (section_rows, section_row_count, "jsonl"),
        "fragments.jsonl": (fragment_rows, fragment_row_count, "jsonl"),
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
        "research/page_index.json": ((None,), 1, "page_index"),
        "statistics/keyness.jsonl": (corpus.keyness, len(corpus.keyness), "jsonl"),
        "statistics/overlaps.jsonl": (overlaps, None, "jsonl"),
    }

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    generations_dir = directory / ".generations"
    generations_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix=".staging-", dir=generations_dir))
    temporary_files: dict[str, Path] = {}
    artifact_rows = []
    page_index: dict[str, dict[str, list[dict[str, int]]]] = {}
    try:
        for filename, value in research.items():
            record_count = len(value) if isinstance(value, list) else 1
            format_name = "jsonl" if filename.endswith(".jsonl") else "markdown" if filename.endswith(".md") else "json"
            records[filename] = (value if isinstance(value, list) else (value,), record_count, format_name)
        if report_mode == "ai":
            selected_keyphrases = _select_ai_keyphrases(
                research["research/keyphrases.jsonl"], corpus.query_coverage
            )
            records["README.md"] = (
                (_ai_readme(research, len(selected_keyphrases)),), 1, "markdown"
            )
            records["research/keyphrases.jsonl"] = (
                selected_keyphrases, len(selected_keyphrases), "jsonl"
            )
            keyphrase_statuses = research["research/keyphrase_status.jsonl"]
            compact_statuses = [
                {key: value for key, value in row.items() if key != "unlinked_phrases"}
                for row in keyphrase_statuses
                if isinstance(row, Mapping)
            ] if isinstance(keyphrase_statuses, list) else []
            records["research/keyphrase_status.jsonl"] = (
                compact_statuses, len(compact_statuses), "jsonl"
            )
            topic_signals = _ai_topic_signals(corpus)
            records["research/topic_signals.jsonl"] = (
                topic_signals, len(topic_signals), "jsonl"
            )

        for filename in artifact_names:
            items, record_count, format_name = records[filename]
            temporary_directory = staging_dir / Path(filename).parent
            temporary_directory.mkdir(parents=True, exist_ok=True)
            temporary_path = temporary_directory / Path(filename).name
            temporary_files[filename] = temporary_path
            with temporary_path.open("wb") as temporary_file:
                if format_name == "jsonl":
                    written_count = _write_jsonl(temporary_file, items, filename, page_index)
                elif format_name == "json":
                    written_count = _write_json(temporary_file, next(iter(items)))
                elif format_name == "page_index":
                    written_count = _write_json(
                        temporary_file, {"schema_version": 1, "pages": page_index}
                    )
                else:
                    written_count = _write_text(temporary_file, next(iter(items)))
            if record_count is not None and written_count != record_count:
                raise ValueError(f"Unexpected record count while writing {filename}.")
            artifact_rows.append(
                {
                    "filename": filename,
                    "format": "json" if format_name == "page_index" else format_name,
                    "record_count": written_count,
                    "size_bytes": temporary_path.stat().st_size,
                    "sha256": _sha256(temporary_path),
                }
            )

        generation_input = json.dumps(
            [(row["filename"], row["sha256"], row["size_bytes"]) for row in artifact_rows],
            separators=(",", ":"),
        ).encode("utf-8")
        generation_id = hashlib.sha256(generation_input).hexdigest()[:32]
        generation_path = Path(".generations") / generation_id
        final_generation_dir = directory / generation_path
        for row in artifact_rows:
            row["storage_path"] = (generation_path / row["filename"]).as_posix()
        manifest = {
            "schema_version": 9,
            "generation_id": generation_id,
            "generation_path": generation_path.as_posix(),
            "source_manifest": source_manifest_name,
            "page_count": len(facts),
            "skipped_pages": tuple(skipped_pages),
            "analysis_status_counts": dict(sorted(Counter(
                overall_analysis_status(structure, language, fact)
                for structure, language, fact in zip(structures, languages, facts, strict=True)
            ).items())),
            "module_error_page_ids": {
                "structure": tuple(
                    page.page_id for page in structures if page.extraction_errors
                ),
                "language": tuple(
                    page.page_id for page in languages if page.analysis_status == "failed"
                ),
                "facts": tuple(page.page_id for page in facts if page.extraction_errors),
            },
            "artifact_hash_algorithm": "sha256",
            "artifacts": artifact_rows,
        }
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".analysis.json.", suffix=".tmp", dir=directory
        )
        temporary_path = Path(temporary_name)
        temporary_files["analysis.json"] = temporary_path
        with os.fdopen(descriptor, "wb") as temporary_file:
            _write_json(temporary_file, manifest)

        if final_generation_dir.exists():
            for row in artifact_rows:
                existing = final_generation_dir / row["filename"]
                if not existing.is_file() or _sha256(existing) != row["sha256"]:
                    raise ValueError("An existing content-addressed generation failed checksum verification.")
            shutil.rmtree(staging_dir)
        else:
            os.replace(staging_dir, final_generation_dir)
        for filename in artifact_names:
            destination = directory / filename
            destination.parent.mkdir(parents=True, exist_ok=True)
            descriptor, alias_name = tempfile.mkstemp(
                prefix=f".{Path(filename).name}.", suffix=".tmp", dir=destination.parent
            )
            os.close(descriptor)
            alias_path = Path(alias_name)
            temporary_files[f"alias:{filename}"] = alias_path
            alias_path.unlink()
            try:
                os.link(final_generation_dir / filename, alias_path)
            except OSError:
                shutil.copyfile(final_generation_dir / filename, alias_path)
            os.replace(alias_path, destination)
        os.replace(temporary_files["analysis.json"], directory / "analysis.json")
    finally:
        for temporary_path in temporary_files.values():
            try:
                temporary_path.unlink()
            except OSError:
                pass
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        if generations_dir.exists() and not any(generations_dir.iterdir()):
            generations_dir.rmdir()

    return directory / "analysis.json"


def _ai_markdown_names(research: Mapping[str, object]) -> tuple[str, ...]:
    prefixes = ("research/pages/", "research/structured_pages/")
    return tuple(sorted(name for name in research if name.startswith(prefixes)))


def _ai_readme(research: Mapping[str, object], keyphrase_count: int) -> str:
    overview = str(research.get("research/overview.md", ""))
    overview = overview.split("\n## Evidence and statistics", maxsplit=1)[0].strip()
    return f"""# AI-ready content research packet

This packet is deterministic source evidence for creating an article brief or draft. It contains no generated recommendations. Keep each claim linked to its page ID and URL.

{overview}

## Included files

- `research/competitors.jsonl`: page metadata, URL, language, and extraction status.
- `research/pages/`: canonical extracted visible text; not raw HTML.
- `research/structured_pages/`: headings and readable structural fragments.
- `facts.jsonl` and `research/evidence/`: observed candidates and evidence with source references. Fact candidates are unverified.
- `research/keyphrases.jsonl`: {keyphrase_count} linked phrase candidates, at most 20 per page. These are candidate phrases, not mandatory keywords.
- `research/keyphrase_status.jsonl`: compact per-page keyphrase status without long unlinked phrase dumps.
- `research/topic_signals.jsonl`: query relevance, the most relevant main-content sections, and distinctive terms.
- `research/analysis_status.json`: coverage and operation limitations.
- `statistics/overlaps.jsonl`: exact and fuzzy text-overlap observations.

## Interpretation limits

- Only extracted page text is included; it is not the original HTML.
- Search-result locale and page language may differ. Do not treat prices, laws, or market claims from another country as local facts without verification.
- Relevance and keyness are comparisons within this analyzed corpus, not Google rankings or web-wide truth.
- The full corpus, raw keyness table, and all co-occurrence rows are intentionally omitted from this packet; use `full` mode when those raw records are needed.
"""


def _select_ai_keyphrases(
    candidates: object,
    query_coverage: Sequence[object],
    per_page: int = 20,
) -> list[Mapping[str, object]]:
    query_languages = {
        getattr(item, "language", None)
        for item in query_coverage
        if getattr(item, "language", None)
    }
    by_page: dict[str, list[Mapping[str, object]]] = defaultdict(list)
    if not isinstance(candidates, list):
        return []
    for candidate in candidates:
        if not isinstance(candidate, Mapping) or candidate.get("status") != "linked":
            continue
        page_id = candidate.get("page_id")
        phrase = candidate.get("phrase")
        if not isinstance(page_id, str) or not isinstance(phrase, str) or not phrase.strip():
            continue
        if query_languages and candidate.get("language") not in query_languages:
            continue
        by_page[page_id].append(candidate)

    selected = []
    for page_id in sorted(by_page):
        seen_phrases = set()
        ordered = sorted(
            by_page[page_id],
            key=lambda item: (
                float(item.get("score", float("inf"))),
                -int(item.get("occurrence_count", 0)),
                str(item.get("phrase", "")).casefold(),
                str(item.get("scope", "")),
            ),
        )
        for candidate in ordered:
            phrase_key = " ".join(str(candidate["phrase"]).split()).casefold()
            if phrase_key in seen_phrases:
                continue
            seen_phrases.add(phrase_key)
            selected.append(candidate)
            if len(seen_phrases) >= per_page:
                break
    return selected


def _ai_topic_signals(corpus: CorpusAnalysis) -> list[Mapping[str, object]]:
    signals: list[Mapping[str, object]] = [
        {"signal_type": "query_relevance", "page_id": item.page_id, "record": item}
        for item in corpus.query_relevance
    ]

    best_sections = {}
    for item in corpus.section_relevance:
        if item.content_scope != "main":
            continue
        key = (item.page_id, item.query, item.section_id)
        previous = best_sections.get(key)
        if previous is None or item.bm25_score > previous.bm25_score:
            best_sections[key] = item
    sections_by_page = defaultdict(list)
    for item in best_sections.values():
        sections_by_page[(item.page_id, item.query)].append(item)
    for (page_id, _), items in sorted(sections_by_page.items()):
        for item in sorted(
            items,
            key=lambda row: (-row.bm25_score, row.heading_order or 0, row.section_id or ""),
        )[:10]:
            signals.append({"signal_type": "section_relevance", "page_id": page_id, "record": item})

    keyness_by_page = defaultdict(list)
    for item in corpus.keyness:
        if (
            item.direction == "overrepresented"
            and item.term_frequency_in_document >= 2
            and any(character.isalnum() for character in item.term)
        ):
            keyness_by_page[item.page_id].append(item)
    for page_id in sorted(keyness_by_page):
        items = sorted(
            keyness_by_page[page_id],
            key=lambda row: (-row.log_likelihood, -row.term_frequency_in_document, row.term),
        )[:20]
        signals.extend(
            {"signal_type": "keyness", "page_id": page_id, "record": item}
            for item in items
        )
    return signals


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


def _write_jsonl(file, records: Iterable[object], filename: str, page_index) -> int:
    count = 0
    for record in records:
        start = file.tell()
        _write_json(file, record)
        reference = {"offset": start, "length": file.tell() - start}
        for page_id in _record_page_ids(record):
            page_index.setdefault(page_id, {}).setdefault(filename, []).append(reference)
        count += 1
    return count


def _record_page_ids(record: object) -> tuple[str, ...]:
    page_id = record.get("page_id") if isinstance(record, Mapping) else getattr(record, "page_id", None)
    if page_id is not None:
        return (page_id,)
    page_ids = record.get("page_ids", ()) if isinstance(record, Mapping) else getattr(record, "page_ids", ())
    return tuple(page_ids)


def _write_json(file, value: object) -> int:
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
        default=_json_default,
    )
    if isinstance(value, CorpusAnalysis):
        _write_corpus_json(file, value, encoder)
    else:
        _write_json_value(file, value, encoder)
    file.write(b"\n")
    return 1


def _write_corpus_json(file, corpus: CorpusAnalysis, encoder: json.JSONEncoder) -> None:
    """Stream disk-backed co-occurrences while preserving the corpus JSON schema."""
    file.write(b"{")
    for index, field in enumerate(sorted(fields(corpus), key=lambda item: item.name)):
        if index:
            file.write(b",")
        _write_json_value(file, field.name, encoder)
        file.write(b":")
        value = getattr(corpus, field.name)
        if isinstance(value, Sequence) and not isinstance(value, (tuple, list)):
            file.write(b"[")
            for row_index, row in enumerate(value):
                if row_index:
                    file.write(b",")
                _write_json_value(file, row, encoder)
            file.write(b"]")
        else:
            _write_json_value(file, value, encoder)
    file.write(b"}")


def _write_json_value(file, value: object, encoder: json.JSONEncoder) -> None:
    file.write(encoder.encode(value).encode("utf-8"))


def _json_default(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: getattr(value, field.name) for field in fields(value)}
    if isinstance(value, Mapping):
        return dict(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
