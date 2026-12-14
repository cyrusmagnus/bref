import json
from dataclasses import replace
from types import MappingProxyType

import pytest

from bref.analyze.corpus import analyze_corpus
from bref.analyze.export import export_analysis
from bref.analyze.facts import FactCandidate, FactsPage
from bref.analyze.language import LanguagePage
from bref.analyze.structure import (
    BlockObservation,
    Control,
    Heading,
    Link,
    StructuredData,
    StructurePage,
)
from bref.fetch.input import SerpSource

SOURCE = SerpSource("cluster-a", "запрос", "ru", "ru", 1, 1)


def _records():
    structure = StructurePage(
        page_id="page-one",
        url="https://example.com/one",
        final_url="https://example.com/final-one",
        sources=(SOURCE,),
        fetch_status="success",
        fetch_attempts=1,
        fetch_error=None,
        ingest_error=None,
        title="Заголовок",
        declared_language="ru",
        headings=(Heading(1, "Раздел", ()),),
        block_counts=(("paragraph", 1),),
        blocks=(BlockObservation("paragraph", 0, 0),),
        links=(Link("https://example.org", "Источник"),),
        structured_data=(StructuredData("json-ld", 0, {"name": "Товар"}),),
        controls=(Control("button", (("type", "submit"),), ("Купить",)),),
        extraction_errors=(),
    )
    failed_structure = replace(
        structure,
        page_id="page-two",
        url="https://example.com/two",
        final_url=None,
        fetch_status="failed",
        fetch_attempts=3,
        fetch_error="timeout",
        title=None,
        declared_language=None,
        headings=(),
        block_counts=(),
        blocks=(),
        links=(),
        structured_data=(),
        controls=(),
        extraction_errors=("unavailable",),
    )
    facts = FactsPage(
        page_id="page-one",
        url=structure.url,
        final_url=structure.final_url,
        sources=(SOURCE,),
        fetch_status="success",
        fetch_attempts=1,
        fetch_error=None,
        ingest_error=None,
        analysis_status="partial",
        candidates=(
            FactCandidate("price", "₽1 250", "Цена — ₽1 250 сегодня.", 0, 0, False, False),
        ),
        extraction_errors=(),
    )
    failed_facts = FactsPage(
        page_id="page-two",
        url=failed_structure.url,
        final_url=None,
        sources=(SOURCE,),
        fetch_status="failed",
        fetch_attempts=3,
        fetch_error="timeout",
        ingest_error=None,
        analysis_status="failed",
        candidates=(),
        extraction_errors=(),
    )
    return (structure, failed_structure), (facts, failed_facts)


def _analysis_records():
    structures, facts = _records()
    languages = tuple(
        LanguagePage(
            page_id=structure.page_id,
            url=structure.url,
            final_url=structure.final_url,
            sources=structure.sources,
            query_languages=("ru",),
            declared_language=structure.declared_language,
            language_code=structure.declared_language,
            language_status="declared" if structure.declared_language else "unavailable",
            fetch_status=structure.fetch_status,
            fetch_attempts=structure.fetch_attempts,
            fetch_error=structure.fetch_error,
            ingest_error=structure.ingest_error,
            analysis_status="partial" if structure.fetch_status == "success" else "failed",
            character_count=10 if structure.fetch_status == "success" else None,
            paragraph_count=1 if structure.fetch_status == "success" else None,
            sections=(),
            query_matches=() if structure.fetch_status == "success" else None,
        )
        for structure in structures
    )
    return structures, languages, facts, analyze_corpus(structures, languages, facts)


def test_exports_ordered_page_structure_language_facts_and_corpus(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    sibling = tmp_path / "serp.json"
    sibling.write_text('{"preserve":true}', encoding="utf-8")
    output = tmp_path / "analysis"

    manifest_path = export_analysis(output, structures, languages, facts, corpus)

    pages = [json.loads(line) for line in (output / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    structure_rows = [json.loads(line) for line in (output / "structure.jsonl").read_text(encoding="utf-8").splitlines()]
    language_rows = [json.loads(line) for line in (output / "language.jsonl").read_text(encoding="utf-8").splitlines()]
    fact_rows = [json.loads(line) for line in (output / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    corpus_row = json.loads((output / "corpus.json").read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert [page["page_id"] for page in pages] == ["page-one", "page-two"]
    assert pages[0]["sources"][0]["query"] == "запрос"
    assert pages[0]["title"] == "Заголовок"
    assert pages[0]["analysis_status"] == "partial"
    assert pages[0]["language_status"] == "declared"
    assert pages[1]["fetch_status"] == "failed"
    assert pages[1]["fact_extraction_errors"] == []
    assert [row["page_id"] for row in structure_rows] == ["page-one", "page-two"]
    assert structure_rows[0]["structured_data"][0]["data"] == {"name": "Товар"}
    assert [row["page_id"] for row in language_rows] == ["page-one", "page-two"]
    assert language_rows[0]["character_count"] == 10
    assert [row["page_id"] for row in fact_rows] == ["page-one"]
    assert fact_rows[0]["candidate"]["text"] == "₽1 250"
    assert fact_rows[0]["candidate"]["context"] == "Цена — ₽1 250 сегодня."
    assert corpus_row["page_ids"] == ["page-one", "page-two"]
    assert dict(corpus_row["operation_statuses"])["lexical_statistics"] == "unavailable"
    assert manifest == {
        "artifacts": [
            {"filename": "pages.jsonl", "record_count": 2},
            {"filename": "structure.jsonl", "record_count": 2},
            {"filename": "language.jsonl", "record_count": 2},
            {"filename": "facts.jsonl", "record_count": 1},
            {"filename": "corpus.json", "record_count": 1},
        ],
        "page_count": 2,
        "schema_version": 6,
    }
    assert sibling.read_text(encoding="utf-8") == '{"preserve":true}'
    assert "Цена — ₽1 250" not in repr(pages)


def test_serializes_immutable_json_mappings(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    structures = (
        replace(
            structures[0],
            structured_data=(StructuredData("json-ld", 0, MappingProxyType({"name": "Товар"})),),
        ),
        structures[1],
    )

    export_analysis(tmp_path / "analysis", structures, languages, facts, corpus)

    row = json.loads((tmp_path / "analysis" / "structure.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert row["structured_data"][0]["data"] == {"name": "Товар"}


def test_export_is_byte_deterministic_and_replaces_owned_artifacts(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    output = tmp_path / "analysis"
    output.mkdir()
    (output / "pages.jsonl").write_text("old", encoding="utf-8")
    (output / "other.json").write_text("keep", encoding="utf-8")

    export_analysis(output, structures, languages, facts, corpus)
    first = {name: (output / name).read_bytes() for name in ("pages.jsonl", "structure.jsonl", "language.jsonl", "facts.jsonl", "corpus.json", "analysis.json")}
    export_analysis(output, structures, languages, facts, corpus)
    second = {name: (output / name).read_bytes() for name in first}

    assert first == second
    assert (output / "other.json").read_text(encoding="utf-8") == "keep"


def test_rejects_mismatched_or_duplicate_page_ids_before_writing(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    output = tmp_path / "analysis"
    output.mkdir()
    marker = output / "pages.jsonl"
    marker.write_text("unchanged", encoding="utf-8")

    with pytest.raises(ValueError, match="same page IDs in the same order"):
        export_analysis(output, structures, languages, facts[::-1], corpus)
    with pytest.raises(ValueError, match="unique page IDs"):
        export_analysis(
            output, (structures[0], structures[0]), (languages[0], languages[0]),
            (facts[0], facts[0]), corpus,
        )

    assert marker.read_text(encoding="utf-8") == "unchanged"
    assert sorted(path.name for path in output.iterdir()) == ["pages.jsonl"]


def test_rejects_non_finite_json_values_without_changing_existing_artifacts(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    structures = (replace(structures[0], structured_data=(StructuredData("json-ld", 0, {"value": float("nan")}),)), structures[1])
    output = tmp_path / "analysis"
    output.mkdir()
    marker = output / "analysis.json"
    marker.write_text("last-good", encoding="utf-8")

    with pytest.raises(ValueError, match="Out of range float values"):
        export_analysis(output, structures, languages, facts, corpus)

    assert marker.read_text(encoding="utf-8") == "last-good"
    assert sorted(path.name for path in output.iterdir()) == ["analysis.json"]


def test_write_failure_does_not_publish_manifest_and_cleans_temporary_files(tmp_path, monkeypatch):
    import bref.analyze.export as export_module

    structures, languages, facts, corpus = _analysis_records()
    output = tmp_path / "analysis"
    output.mkdir()
    (output / "analysis.json").write_text("last-good-manifest", encoding="utf-8")
    real_replace = export_module.os.replace
    calls = 0

    def fail_on_second_replace(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk error")
        real_replace(source, destination)

    monkeypatch.setattr(export_module.os, "replace", fail_on_second_replace)

    with pytest.raises(OSError, match="disk error"):
        export_analysis(output, structures, languages, facts, corpus)

    assert not (output / "analysis.json").exists()
    assert not list(output.glob("*.tmp"))
    assert not list(output.glob(".*.tmp"))
