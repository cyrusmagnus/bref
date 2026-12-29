import hashlib
import json
from dataclasses import replace
from types import MappingProxyType

import pytest

from bref.analyze.corpus import (
    CorpusDefinition,
    Keyness,
    NgramStatistics,
    ScopedTermStatistics,
    TermStatistics,
    analyze_corpus,
)
from bref.analyze.document import build_document
from bref.analyze.export import export_analysis
from bref.analyze.facts import FactCandidate, FactsPage
from bref.analyze.ingest import IngestedPage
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


def _documents(structures):
    return tuple(
        build_document(IngestedPage(
            page_id=page.page_id,
            url=page.url,
            final_url=page.final_url,
            html_path="page.html",
            html="<h1>Раздел</h1><p>Текст страницы</p>" if page.fetch_status == "success" else None,
            sources=page.sources,
            fetch_status=page.fetch_status,
            fetch_attempts=page.fetch_attempts,
            fetch_error=page.fetch_error,
            ingest_error=page.ingest_error,
        ))
        for page in structures
    )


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


def test_ai_report_exports_curated_sources_without_full_corpus_files(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    output = tmp_path / "ai-report"

    manifest_path = export_analysis(
        output, structures, languages, facts, corpus, _documents(structures), report_mode="ai"
    )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact_names = {row["filename"] for row in manifest["artifacts"]}
    assert "README.md" in artifact_names
    assert "facts.jsonl" in artifact_names
    assert "research/competitors.jsonl" in artifact_names
    assert "research/topic_signals.jsonl" in artifact_names
    assert any(name.startswith("research/pages/") for name in artifact_names)
    assert any(name.startswith("research/structured_pages/") for name in artifact_names)
    assert "corpus.json" not in artifact_names
    assert "language.jsonl" not in artifact_names
    assert "statistics/keyness.jsonl" not in artifact_names
    assert not (output / "corpus.json").exists()


def test_exports_ordered_page_structure_language_facts_and_corpus(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    sibling = tmp_path / "serp.json"
    sibling.write_text('{"preserve":true}', encoding="utf-8")
    output = tmp_path / "analysis"

    documents = _documents(structures)
    manifest_path = export_analysis(output, structures, languages, facts, corpus, documents)

    pages = [json.loads(line) for line in (output / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    structure_rows = [json.loads(line) for line in (output / "structure.jsonl").read_text(encoding="utf-8").splitlines()]
    language_rows = [json.loads(line) for line in (output / "language.jsonl").read_text(encoding="utf-8").splitlines()]
    fact_rows = [json.loads(line) for line in (output / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    section_rows = [json.loads(line) for line in (output / "sections.jsonl").read_text(encoding="utf-8").splitlines()]
    fragment_rows = [json.loads(line) for line in (output / "fragments.jsonl").read_text(encoding="utf-8").splitlines()]
    corpus_row = json.loads((output / "corpus.json").read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert [page["page_id"] for page in pages] == ["page-one", "page-two"]
    assert pages[0]["sources"][0]["query"] == "запрос"
    assert pages[0]["title"] == "Заголовок"
    assert pages[0]["full_text"] == "Раздел Текст страницы"
    assert pages[0]["fragment_coverage"]["coverage_ratio"] == 1.0
    assert pages[0]["analysis_status"] == "partial"
    assert pages[0]["language_status"] == "declared"
    assert pages[1]["fetch_status"] == "failed"
    assert pages[1]["fact_extraction_errors"] == []
    assert [row["page_id"] for row in structure_rows] == ["page-one", "page-two"]
    assert [row["heading"] for row in section_rows] == ["Раздел"]
    start, end = section_rows[0]["char_start"], section_rows[0]["char_end"]
    assert pages[0]["full_text"][start:end] == "Раздел Текст страницы"
    assert [row["text"] for row in fragment_rows] == ["Раздел", "Текст страницы"]
    assert structure_rows[0]["structured_data"][0]["data"] == {"name": "Товар"}
    assert [row["page_id"] for row in language_rows] == ["page-one", "page-two"]
    assert language_rows[0]["character_count"] == 10
    assert [row["page_id"] for row in fact_rows] == ["page-one"]
    assert fact_rows[0]["candidate"]["text"] == "₽1 250"
    assert fact_rows[0]["candidate"]["context"] == "Цена — ₽1 250 сегодня."
    assert corpus_row["page_ids"] == ["page-one", "page-two"]
    assert dict(corpus_row["operation_statuses"])["lexical_statistics"] == "unavailable"
    assert corpus_row["keyness"] == []
    page_index = json.loads((output / "research" / "page_index.json").read_text(encoding="utf-8"))
    record_reference = page_index["pages"]["page-one"]["pages.jsonl"][0]
    with (output / "pages.jsonl").open("rb") as page_file:
        page_file.seek(record_reference["offset"])
        indexed_page = json.loads(page_file.read(record_reference["length"]))
    assert indexed_page["page_id"] == "page-one"
    assert (output / "statistics" / "keyness.jsonl").read_text(encoding="utf-8") == ""
    assert manifest["page_count"] == 2
    assert manifest["schema_version"] == 9
    pages_artifact = next(row for row in manifest["artifacts"] if row["filename"] == "pages.jsonl")
    assert (output / "pages.jsonl").samefile(output / pages_artifact["storage_path"])
    artifact_counts = {row["filename"]: row["record_count"] for row in manifest["artifacts"]}
    assert artifact_counts == {
        "pages.jsonl": 2,
        "structure.jsonl": 2,
        "sections.jsonl": 1,
        "fragments.jsonl": 2,
        "language.jsonl": 2,
        "facts.jsonl": 1,
        "corpus.json": 1,
        "statistics/keyness.jsonl": 0,
        "statistics/overlaps.jsonl": 0,
        "research/overview.md": 1,
        "research/summary.json": 1,
        "research/competitors.jsonl": 2,
        "research/corpus_summary.json": 1,
        "research/data_index.json": 1,
        "research/keyphrases.jsonl": 0,
        "research/keyphrase_status.jsonl": 2,
        "research/analysis_status.json": 1,
        "research/page_index.json": 1,
        f"research/pages/{hashlib.sha256(b'page-one').hexdigest()[:16]}.md": 1,
        f"research/pages/{hashlib.sha256(b'page-two').hexdigest()[:16]}.md": 1,
        "research/evidence/commercial.jsonl": 2,
        "research/evidence/authorship.jsonl": 0,
        "research/evidence/geo-aeo.jsonl": 6,
        "research/evidence/international-seo.jsonl": 0,
        f"research/structured_pages/{hashlib.sha256(b'page-one').hexdigest()[:16]}.md": 1,
        f"research/structured_pages/{hashlib.sha256(b'page-two').hexdigest()[:16]}.md": 1,
    }
    research_summary = json.loads((output / "research" / "summary.json").read_text(encoding="utf-8"))
    overview = (output / "research" / "overview.md").read_text(encoding="utf-8")
    assert research_summary["top_terms"]["shown_count"] == 0
    assert "does not interpret meaning" in overview
    for artifact in manifest["artifacts"]:
        data = (output / artifact["filename"]).read_bytes()
        assert artifact["size_bytes"] == len(data)
        assert artifact["sha256"] == hashlib.sha256(data).hexdigest()
        assert artifact["format"] == (
            "jsonl" if artifact["filename"].endswith("jsonl")
            else "markdown" if artifact["filename"].endswith(".md") else "json"
        )
    assert sibling.read_text(encoding="utf-8") == '{"preserve":true}'
    previous_generation = output / manifest["generation_path"]
    previous_generation_data = (previous_generation / "pages.jsonl").read_bytes()

    changed_structures = (replace(structures[0], title="Changed title"), structures[1])
    export_analysis(output, changed_structures, languages, facts, corpus, documents)

    next_manifest = json.loads((output / "analysis.json").read_text(encoding="utf-8"))
    assert next_manifest["generation_id"] != manifest["generation_id"]
    assert previous_generation.exists()
    assert (previous_generation / "pages.jsonl").read_bytes() == previous_generation_data
    generation_artifact = output / next_manifest["artifacts"][0]["storage_path"]
    assert generation_artifact.read_bytes() == (output / "pages.jsonl").read_bytes()
    assert "Цена — ₽1 250" not in repr(pages)


def test_exports_method_tagged_fuzzy_overlap_candidates(tmp_path):
    structures, languages, facts, _ = _analysis_records()
    structures = (structures[0], replace(
        structures[1], fetch_status="success", fetch_attempts=1,
        fetch_error=None,
    ))
    languages = tuple(replace(
        page, fetch_status="success", fetch_attempts=1, fetch_error=None,
        analysis_status="partial",
    ) for page in languages)
    facts = tuple(replace(
        page, fetch_status="success", fetch_attempts=1, fetch_error=None,
        analysis_status="partial",
    ) for page in facts)
    texts = (
        "A practical guide to durable product design and maintenance.",
        "A practical guide to durable product design and maintenanc.",
    )
    documents = tuple(
        build_document(IngestedPage(
            page_id=page.page_id,
            url=page.url,
            final_url=page.final_url,
            html_path="page.html",
            html=f"<p>{text}</p>",
            sources=page.sources,
            fetch_status="success",
            fetch_attempts=1,
            fetch_error=None,
            ingest_error=None,
        ))
        for page, text in zip(structures, texts, strict=True)
    )
    corpus = analyze_corpus(structures, languages, facts)

    export_analysis(tmp_path / "analysis", structures, languages, facts, corpus, documents)

    rows = [
        json.loads(line)
        for line in (tmp_path / "analysis" / "statistics" / "overlaps.jsonl")
        .read_text(encoding="utf-8").splitlines()
    ]
    fuzzy = next(row for row in rows if row.get("comparison_method") == "rapidfuzz.fuzz.ratio")
    assert fuzzy["page_ids"] == ["page-one", "page-two"]
    assert fuzzy["candidate_method"] == "shared_character_3gram"
    assert fuzzy["threshold"] == 85.0


def test_exports_full_keyness_rows_separately_from_corpus_summary(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    corpus = replace(
        corpus,
        keyness=(Keyness("page-one", "ru", "тест", 2.5, "page"),),
    )

    export_analysis(tmp_path / "analysis", structures, languages, facts, corpus, _documents(structures))

    row = json.loads(
        (tmp_path / "analysis" / "statistics" / "keyness.jsonl")
        .read_text(encoding="utf-8").splitlines()[0]
    )
    corpus_row = json.loads((tmp_path / "analysis" / "corpus.json").read_text(encoding="utf-8"))
    assert row == {
        "content_scope": "full_document",
        "corpus_id": None,
        "direction": "page",
        "document_per_thousand": 0.0,
        "document_token_count": 0,
        "language": "ru",
        "log_likelihood": 2.5,
        "page_id": "page-one",
        "reference_corpus_id": "document_vs_remaining_language_corpus",
        "reference_per_thousand": 0.0,
        "reference_token_count": 0,
        "representation": "lemma_or_surface_fallback",
        "term": "тест",
        "term_frequency_in_document": 0,
        "term_frequency_in_reference": 0,
    }
    assert corpus_row["keyness"] == []


def test_research_summary_separates_term_and_ngram_ranks_by_language(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    corpus = replace(
        corpus,
        term_statistics=(
            TermStatistics("en", "hotel", 10, 1, 1.0, (), (), "surface"),
            TermStatistics("ru", "отель", 8, 1, 1.0, (), (), "surface"),
        ),
        ngram_statistics=(
            NgramStatistics("en", 2, "hotel room", 4, 1, ("page-one",)),
            NgramStatistics("ru", 2, "номер отеля", 3, 1, ("page-one",)),
        ),
        corpus_definitions=(CorpusDefinition("zone", "main", "surface", ("page-one",), 3),),
        scoped_term_statistics=(
            ScopedTermStatistics("zone", "main", "surface", "hotel", 2, 1, ("page-one",)),
        ),
    )

    export_analysis(
        tmp_path / "analysis", structures, languages, facts, corpus,
        _documents(structures), summary_limit=1,
    )

    summary = json.loads((tmp_path / "analysis" / "research" / "summary.json").read_text(encoding="utf-8"))
    assert set(summary["top_terms_by_language"]) == {"en", "ru"}
    assert set(summary["top_ngrams_by_language"]) == {"en", "ru"}
    assert summary["top_terms_by_language"]["en"]["shown_count"] == 1
    assert summary["top_terms_by_language"]["en"]["items"][0]["term"] == "hotel"
    assert summary["top_terms_by_language"]["en"]["items"][0]["representation"] in {"surface", "lemma"}
    assert summary["top_ngrams_by_language"]["ru"]["items"][0]["term"] == "номер отеля"
    assert summary["top_ngrams_by_language"]["ru"]["items"][0]["representation"] == "surface"
    assert summary["top_terms"]["aggregation_scope"] == "all_languages_combined_not_comparable"
    scoped = summary["top_terms_by_corpus"][0]
    assert (scoped["scope"], scoped["key"], scoped["token_representation"]) == (
        "zone", "main", "surface"
    )
    assert scoped["items"][0]["term"] == "hotel"


def test_page_status_does_not_inherit_partial_fact_module_status(tmp_path):
    structures, languages, facts, _ = _analysis_records()
    languages = tuple(replace(language, analysis_status="complete") for language in languages)
    corpus = analyze_corpus(structures, languages, facts)

    export_analysis(tmp_path / "analysis", structures, languages, facts, corpus, _documents(structures))

    page = json.loads((tmp_path / "analysis" / "pages.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert page["fact_analysis_status"] == "partial"
    assert page["analysis_status"] == "complete"


def test_serializes_immutable_json_mappings(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    structures = (
        replace(
            structures[0],
            structured_data=(StructuredData("json-ld", 0, MappingProxyType({"name": "Товар"})),),
        ),
        structures[1],
    )

    export_analysis(tmp_path / "analysis", structures, languages, facts, corpus, _documents(structures))

    row = json.loads((tmp_path / "analysis" / "structure.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert row["structured_data"][0]["data"] == {"name": "Товар"}


def test_export_is_byte_deterministic_and_replaces_owned_artifacts(tmp_path):
    structures, languages, facts, corpus = _analysis_records()
    output = tmp_path / "analysis"
    output.mkdir()
    (output / "pages.jsonl").write_text("old", encoding="utf-8")
    (output / "other.json").write_text("keep", encoding="utf-8")

    export_analysis(output, structures, languages, facts, corpus, _documents(structures))
    first = {name: (output / name).read_bytes() for name in ("pages.jsonl", "structure.jsonl", "sections.jsonl", "fragments.jsonl", "language.jsonl", "facts.jsonl", "corpus.json", "analysis.json")}
    export_analysis(output, structures, languages, facts, corpus, _documents(structures))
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
        export_analysis(output, structures, languages, facts[::-1], corpus, _documents(structures))
    with pytest.raises(ValueError, match="unique page IDs"):
        export_analysis(
            output, (structures[0], structures[0]), (languages[0], languages[0]),
            (facts[0], facts[0]), corpus, _documents((structures[0], structures[0])),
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
        export_analysis(output, structures, languages, facts, corpus, _documents(structures))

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
        export_analysis(output, structures, languages, facts, corpus, _documents(structures))

    assert (output / "analysis.json").read_text(encoding="utf-8") == "last-good-manifest"
    assert not list(output.glob("*.tmp"))
    assert not list(output.glob(".*.tmp"))
