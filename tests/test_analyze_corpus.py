import json
from dataclasses import fields, replace
from io import BytesIO
from itertools import islice
from pathlib import Path

import pytest

import bref.analyze.cooccurrence_store as cooccurrence_store_module
import bref.analyze.corpus as corpus_module
from bref.analyze.corpus import _cooccurrences, _iter_pair_indices, analyze_corpus
from bref.analyze.export import _write_json
from bref.analyze.facts import FactCandidate, FactsPage
from bref.analyze.language import (
    LanguagePage,
    NgramFrequency,
    QueryMatch,
    QueryOccurrence,
    TokenOccurrence,
    TokenQueryMatch,
)
from bref.analyze.spill import SpillableRecords
from bref.analyze.structure import BlockObservation, StructurePage
from bref.fetch.input import SerpSource

SOURCE = SerpSource("cluster-a", "casino бонус", "pl", "pl", 1, 1)


def test_cooccurrence_pair_indices_are_generated_lazily_and_respect_window():
    pairs = _iter_pair_indices(1_000_000_000, 2)

    assert list(islice(pairs, 5)) == [(0, 1), (0, 2), (1, 2), (1, 3), (2, 3)]


def test_analyze_corpus_can_skip_expensive_cooccurrences(monkeypatch):
    structures, languages, facts = _records()

    def fail_if_called(*args, **kwargs):
        pytest.fail("co-occurrence analysis should be skipped")

    monkeypatch.setattr(corpus_module, "_cooccurrences", fail_if_called)
    result = analyze_corpus(
        structures, languages, facts, include_cooccurrences=False
    )

    assert tuple(result.cooccurrences) == ()
    assert dict(result.operation_statuses)["cooccurrences"] == "skipped"
    assert result.analysis_status == "partial"


def test_spill_reuses_serialized_context_and_unit_values(monkeypatch):
    _, languages, _ = _records()
    page = replace(
        languages[0],
        tokens=tuple(
            TokenOccurrence(
                0, index, term, term, index * 6, index * 6 + len(term),
                sentence_order=0, block_order=0, section_id="section-1",
                fragment_id="fragment-1", zone="main",
            )
            for index, term in enumerate(("hotel", "room", "hotel", "price"))
        ),
    )
    calls = {3: 0, 5: 0}
    dumps = cooccurrence_store_module.json.dumps

    def counted(value, *args, **kwargs):
        if isinstance(value, tuple) and len(value) in calls:
            calls[len(value)] += 1
        return dumps(value, *args, **kwargs)

    monkeypatch.setattr(cooccurrence_store_module.json, "dumps", counted)
    results = _cooccurrences((page,), spill_threshold=1)
    try:
        assert calls == {3: 1, 5: 4}
    finally:
        results.close()


def test_spilled_cooccurrence_aggregation_matches_in_memory_results():
    _, languages, _ = _records()
    page = replace(
        languages[0],
        tokens=tuple(
            TokenOccurrence(
                None, index, term, term, index * 6, index * 6 + len(term),
                sentence_order=0, block_order=0, zone="main",
            )
            for index, term in enumerate(("hotel", "room", "hotel", "price"))
        ),
    )

    spilled = _cooccurrences((page,), spill_threshold=1)
    in_memory = _cooccurrences((page,), spill_threshold=1000)

    assert tuple(spilled) == in_memory
    assert tuple(spilled) == tuple(_cooccurrences((page,), spill_threshold=1))
    store_path = spilled._store._temporary_directory.name
    spilled.close()
    assert not Path(store_path).exists()
    with pytest.raises(RuntimeError, match="closed"):
        tuple(spilled)


def test_corpus_result_spilling_preserves_statistics_and_serialized_data(monkeypatch):
    structures, languages, facts = _records()
    languages = tuple(
        replace(
            page,
            tokens=tuple(
                TokenOccurrence(
                    None, index, term, term, index * 6, index * 6 + len(term),
                    sentence_order=0, block_order=0, zone="main",
                )
                for index, term in enumerate(("hotel", "room", "price"))
            ),
        )
        if page.fetch_status == "success" else page
        for page in languages
    )
    expected = analyze_corpus(structures, languages, facts)
    monkeypatch.setattr(
        corpus_module, "SpillableRecords", lambda: SpillableRecords(threshold=1)
    )
    spilled = analyze_corpus(structures, languages, facts)

    for field in fields(spilled):
        actual = getattr(spilled, field.name)
        wanted = getattr(expected, field.name)
        if isinstance(actual, (tuple, list)):
            assert actual == wanted
        else:
            assert tuple(actual) == tuple(wanted)
    actual_json, expected_json = BytesIO(), BytesIO()
    _write_json(actual_json, spilled)
    _write_json(expected_json, expected)
    assert actual_json.getvalue() == expected_json.getvalue()
    spilled.close()


def test_corpus_json_streams_spilled_cooccurrences_without_changing_records():
    structures, languages, facts = _records()
    page = replace(
        languages[0],
        tokens=tuple(
            TokenOccurrence(
                None, index, term, term, index * 6, index * 6 + len(term),
                sentence_order=0, block_order=0, zone="main",
            )
            for index, term in enumerate(("hotel", "room", "price"))
        ),
    )
    corpus = analyze_corpus(structures, (page, *languages[1:]), facts)
    spilled = _cooccurrences((page,), spill_threshold=1)
    expected = _cooccurrences((page,), spill_threshold=1000)
    output = BytesIO()
    expected_output = BytesIO()

    _write_json(output, replace(corpus, cooccurrences=spilled))
    _write_json(expected_output, replace(corpus, cooccurrences=expected))

    spilled_rows = json.loads(output.getvalue())["cooccurrences"]
    expected_rows = json.loads(expected_output.getvalue())["cooccurrences"]
    assert spilled_rows == expected_rows
    spilled.close()


def _records():
    structure = StructurePage(
        page_id="page-one", url="https://one.test", final_url=None, sources=(SOURCE,),
        fetch_status="success", fetch_attempts=1, fetch_error=None, ingest_error=None,
        title="One", declared_language="pl", headings=(),
        block_counts=(("paragraph", 2), ("table", 1)),
        blocks=(BlockObservation("paragraph", 0, None), BlockObservation("table", 1, None)),
        links=(), structured_data=(), controls=(), extraction_errors=(),
    )
    structure_two = replace(
        structure, page_id="page-two", url="https://two.test",
        block_counts=(("paragraph", 1),),
        blocks=(BlockObservation("paragraph", 0, None),),
    )
    failed_structure = replace(
        structure, page_id="page-failed", url="https://failed.test", fetch_status="failed",
        fetch_error="timeout", block_counts=(), blocks=(),
    )

    language = LanguagePage(
        page_id="page-one", url=structure.url, final_url=None, sources=(SOURCE,),
        query_languages=("pl",), declared_language="pl", language_code="pl",
        language_status="declared", fetch_status="success", fetch_attempts=1,
        fetch_error=None, ingest_error=None, analysis_status="partial", character_count=20,
        paragraph_count=2, sections=(),
        query_matches=(QueryMatch(SOURCE, 2, (QueryOccurrence(None, "casino bonus"),)),),
    )
    language_two = replace(language, page_id="page-two", url=structure_two.url, query_matches=())
    language_failed = replace(
        language, page_id="page-failed", url=failed_structure.url, fetch_status="failed",
        query_matches=None, language_code=None, declared_language=None, language_status="unavailable",
        analysis_status="failed", character_count=None, paragraph_count=None,
    )

    candidate = FactCandidate("price", "20 zł", "Cena 20 zł", 0, None, False, False)
    facts = FactsPage(
        page_id="page-one", url=structure.url, final_url=None, sources=(SOURCE,),
        fetch_status="success", fetch_attempts=1, fetch_error=None, ingest_error=None,
        analysis_status="partial", candidates=(candidate,), extraction_errors=(),
    )
    facts_two = replace(facts, page_id="page-two", url=structure_two.url, candidates=(candidate, candidate))
    facts_failed = replace(
        facts, page_id="page-failed", url=failed_structure.url, fetch_status="failed",
        analysis_status="failed", candidates=(),
    )
    return (structure, structure_two, failed_structure), (language, language_two, language_failed), (facts, facts_two, facts_failed)


def test_aggregates_observed_coverage_formats_and_exact_candidate_recurrence():
    structures, languages, facts = _records()

    result = analyze_corpus(structures, languages, facts)

    assert result.page_ids == ("page-one", "page-two", "page-failed")
    assert result.structure_available_page_ids == ("page-one", "page-two")
    assert result.language_declarations == (("pl", 2),)
    assert [(item.kind, item.observed_page_count, item.total_block_count) for item in result.format_coverage] == [
        ("paragraph", 2, 3),
        ("table", 1, 1),
    ]
    assert result.query_coverage[0].query == SOURCE.query
    assert result.query_coverage[0].cluster_id == SOURCE.cluster_id
    assert result.query_coverage[0].source_page_ids == ("page-one", "page-two", "page-failed")
    assert result.query_coverage[0].available_page_ids == ("page-one", "page-two")
    assert result.query_coverage[0].matched_page_ids == ("page-one",)
    assert result.query_coverage[0].occurrence_count == 2
    assert result.candidate_recurrence[0].kind == "price"
    assert result.candidate_recurrence[0].text == "20 zł"
    assert result.candidate_recurrence[0].page_ids == ("page-one", "page-two")
    assert result.candidate_recurrence[0].occurrence_count == 3
    assert result.analysis_status == "partial"
    assert dict(result.operation_statuses)["lexical_statistics"] == "unavailable"
    metrics = result.descriptive_page_metrics[0]
    assert metrics.character_count == 20
    assert metrics.paragraph_count == 2
    assert metrics.heading_count == 0
    assert metrics.table_count == 0


def test_composite_corpora_isolate_cluster_geo_language_scope_and_deduplicate_sources():
    structures, languages, facts = _records()
    source_uz = replace(SOURCE, cluster_id="restaurant_automation", geo="uz", language="ru")
    first = replace(
        languages[0], url="https://shop.example.com", sources=(source_uz, replace(source_uz, serp_rank=2)), language_code="ru",
        tokens=(TokenOccurrence(None, 0, "robot", "robot", 0, 5, zone="main"),),
    )
    dental = replace(
        languages[1], sources=(replace(source_uz, cluster_id="dentistry"),), language_code="ru",
        tokens=(TokenOccurrence(None, 0, "implant", "implant", 0, 7, zone="main"),),
    )

    result = analyze_corpus(structures, (first, dental, languages[2]), facts)

    corpus = next(
        item for item in result.corpus_definitions
        if item.scope == "composite" and item.cluster_id == "restaurant_automation"
        and item.content_scope == "main" and item.token_representation == "surface"
    )
    assert corpus.document_language == "ru"
    assert corpus.query_language == "ru"
    assert corpus.geo == "uz"
    assert corpus.document_count == 1
    assert corpus.query_ids == (source_uz.query,)
    terms = [
        item for item in result.scoped_term_statistics
        if item.corpus_id == corpus.corpus_id
    ]
    assert [(item.term, item.frequency, item.document_frequency) for item in terms] == [("robot", 1, 1)]
    assert corpus.registered_domain_count == 1


def test_query_relevance_handles_successful_pages_without_tokens():
    structures, languages, facts = _records()
    empty_page = replace(
        languages[0], tokens=(), token_count=0,
        token_query_matches=(TokenQueryMatch(SOURCE, 0, 0, (), query_terms=("casino", "bonus")),),
    )

    result = analyze_corpus(structures[:1], (empty_page,), facts[:1], include_cooccurrences=False)

    assert result.query_relevance[0].tf_idf_score == 0
    assert result.query_relevance[0].bm25_score == 0


def test_composite_query_scores_ignore_pages_from_another_cluster():
    structures, languages, facts = _records()
    source = replace(SOURCE, cluster_id="hotel", query="robot", geo="uz", language="ru")
    first = replace(languages[0], language_code="ru", sources=(source,),
                    tokens=(TokenOccurrence(None, 0, "robot", "robot", 0, 5, zone="main"),),
                    token_query_matches=(TokenQueryMatch(source, 0, 0, (), query_terms=("robot",)),))
    second = replace(languages[1], language_code="ru", sources=(source,),
                     tokens=(TokenOccurrence(None, 0, "robot", "robot", 0, 5, zone="main"),
                             TokenOccurrence(None, 1, "rooms", "room", 6, 11, zone="main")))
    other_source = replace(source, cluster_id="dentistry")
    unrelated = replace(languages[2], page_id="unrelated", language_code="ru", fetch_status="success",
                        ingest_error=None, sources=(other_source,),
                        tokens=tuple(TokenOccurrence(None, index, "robot", "robot", index * 6, index * 6 + 5, zone="main")
                                     for index in range(100)))

    baseline = analyze_corpus(structures, (first, second, languages[2]), facts)
    structures_with_unrelated = (*structures[:2], replace(structures[2], page_id="unrelated", url=unrelated.url))
    facts_with_unrelated = (*facts[:2], replace(facts[2], page_id="unrelated", url=unrelated.url))
    with_unrelated = analyze_corpus(structures_with_unrelated, (first, second, unrelated), facts_with_unrelated)
    baseline_row = next(item for item in baseline.query_relevance if item.corpus_id and item.page_id == first.page_id)
    unrelated_row = next(item for item in with_unrelated.query_relevance if item.corpus_id == baseline_row.corpus_id and item.page_id == first.page_id)

    assert unrelated_row == baseline_row
    assert all(item.corpus_id != baseline_row.corpus_id for item in with_unrelated.keyness if item.page_id == "unrelated")


def test_scores_section_relevance_with_documented_bm25_method():
    structures, languages, facts = _records()
    relevance_page = replace(
        languages[0],
        tokens=(
            TokenOccurrence(1, 0, "Hotel", "hotel", 0, 5, section_id="section-one"),
            TokenOccurrence(1, 1, "room", "room", 6, 10, section_id="section-one"),
            TokenOccurrence(2, 2, "unrelated", "unrelated", 11, 20, section_id="section-two"),
        ),
        token_query_matches=(
            TokenQueryMatch(SOURCE, 2, 2, (), query_terms=("hotel", "room")),
        ),
    )

    result = analyze_corpus(structures, (relevance_page, languages[1], languages[2]), facts)

    section_scores = {
        item.section_id: item for item in result.section_relevance
        if item.page_id == relevance_page.page_id
    }
    assert section_scores["section-one"].bm25_score > section_scores["section-two"].bm25_score
    assert section_scores["section-one"].query_term_count == 2
    assert section_scores["section-one"].score_method.startswith("section_bm25(")


def test_defines_deduplicated_scoped_corpora_and_separate_term_representations():
    structures, languages, facts = _records()
    first = replace(
        languages[0],
        sources=(SOURCE, SOURCE),
        tokens=(
            TokenOccurrence(None, 0, "Hotels", "hotel", 0, 6, zone="main"),
            TokenOccurrence(None, 1, "rooms", "room", 7, 12, zone="footer"),
        ),
    )
    second = replace(
        languages[1],
        tokens=(TokenOccurrence(None, 0, "Hotel", "hotel", 0, 5, zone="main"),),
    )

    result = analyze_corpus(structures, (first, second, languages[2]), facts)

    cluster_corpus = next(
        item for item in result.corpus_definitions
        if (item.scope, item.key, item.token_representation) == ("cluster", "cluster-a", "surface")
    )
    assert cluster_corpus.page_ids == ("page-one", "page-two")
    assert cluster_corpus.token_count == 3
    hotel_lemmas = next(
        item for item in result.scoped_term_statistics
        if (item.scope, item.key, item.token_representation, item.term)
        == ("cluster", "cluster-a", "lemma", "hotel")
    )
    assert hotel_lemmas.frequency == 2
    assert hotel_lemmas.document_frequency == 2
    main_corpus = next(
        item for item in result.corpus_definitions
        if (item.scope, item.key, item.token_representation) == ("zone", "main", "surface")
    )
    assert main_corpus.page_ids == ("page-one", "page-two")
    assert main_corpus.token_count == 2


def test_keeps_surface_and_lemma_statistics_separate():
    structures, languages, facts = _records()
    page = replace(
        languages[0],
        language_code="en",
        tokens=(
            TokenOccurrence(None, 0, "Hotels", "hotel", 0, 6),
            TokenOccurrence(None, 1, "HOTELS", "hotel", 7, 13),
            TokenOccurrence(None, 2, "2027", None, 14, 18, token_kind="number"),
        ),
    )

    result = analyze_corpus(structures[:1], (page,), facts[:1])

    surface = next(
        item for item in result.term_statistics
        if item.representation == "surface" and item.term == "hotels"
    )
    lemma = next(
        item for item in result.term_statistics
        if item.representation == "lemma" and item.term == "hotel"
    )
    assert surface.collection_frequency == 2
    assert lemma.collection_frequency == 2
    assert not any(
        item.representation == "lemma" and item.term == "hotels"
        for item in result.term_statistics
    )
    assert next(item for item in result.term_statistics if item.term == "2027").representation == "surface"


def test_computes_lexical_corpus_metrics_and_query_relevance():
    structures, languages, facts = _records()
    source = SerpSource("cluster-en", "hotel room", "en", "en", 1, 1)
    first_tokens = tuple(
        TokenOccurrence(None, index, term, lemma, index * 6, index * 6 + len(term))
        for index, (term, lemma) in enumerate((("Hotel", "hotel"), ("room", "room"), ("hotels", "hotel")))
    )
    second_tokens = tuple(
        TokenOccurrence(None, index, term, lemma, index * 6, index * 6 + len(term))
        for index, (term, lemma) in enumerate((("hotel", "hotel"), ("bed", "bed")))
    )
    first_language = replace(
        languages[0], language_code="en", tokens=first_tokens, token_count=3,
        token_query_matches=(TokenQueryMatch(source, 0, 1, (), ("hotel", "room")),),
        ngram_frequencies=(NgramFrequency(None, 2, "hotel room", 1),),
    )
    second_language = replace(
        languages[1], language_code="en", tokens=second_tokens, token_count=2,
        token_query_matches=(TokenQueryMatch(source, 1, 1, (), ("hotel", "room")),),
        ngram_frequencies=(NgramFrequency(None, 2, "hotel bed", 1),),
    )

    result = analyze_corpus(structures[:2], (first_language, second_language), facts[:2])

    terms = {item.term: item for item in result.term_statistics}
    assert terms["hotel"].collection_frequency == 3
    assert terms["hotel"].document_frequency == 2
    assert terms["hotel"].idf == pytest.approx(1.0)
    assert any(item.term == "hotel room" and item.occurrence_count == 1 for item in result.ngram_statistics)
    assert result.query_relevance[0].page_id == "page-one"
    assert result.query_relevance[0].tf_idf_score > 0
    assert result.query_relevance[0].bm25_score > 0
    hotel_room = next(
        item for item in result.collocations if item.left == "hotel" and item.right == "room"
    )
    assert hotel_room.document_frequency == 1
    assert hotel_room.domain_frequency == 1
    assert hotel_room.log_likelihood >= 0
    assert hotel_room.dice == pytest.approx(2 / 3)
    assert hotel_room.scope == "adjacent_within_sentence_and_block"
    assert hotel_room.occurrences == ()
    room_keyness = next(
        item for item in result.keyness if item.page_id == "page-one" and item.term == "room"
    )
    assert room_keyness.term_frequency_in_document == 1
    assert room_keyness.term_frequency_in_reference == 0
    assert room_keyness.document_token_count == 3
    assert room_keyness.reference_token_count == 2
    assert room_keyness.document_per_thousand == pytest.approx(1000 / 3)
    assert room_keyness.reference_per_thousand == 0
    assert room_keyness.reference_corpus_id == "document_vs_remaining_language_corpus"
    assert not any(item.page_id == "page-one" and item.term == "bed" for item in result.keyness)
    assert result.content_overlaps[0].shared_terms == ("hotel",)
    assert dict(result.operation_statuses)["lexical_statistics"] == "computed"


def test_cooccurrence_scopes_distinguish_sentence_and_block_windows():
    structures, languages, facts = _records()
    tokens = (
        TokenOccurrence(1, 0, "hotel", "hotel", 0, 5, sentence_order=0, block_order=0, section_id="s1"),
        TokenOccurrence(1, 1, "room", "room", 6, 10, sentence_order=1, block_order=0, section_id="s1"),
    )
    page = replace(languages[0], language_code="en", tokens=tokens)

    result = analyze_corpus(structures[:1], (page,), facts[:1])

    sentence_pairs = {
        (item.left_term, item.right_term)
        for item in result.cooccurrences if item.scope == "sentence"
    }
    block_pair = next(
        item for item in result.cooccurrences
        if item.method == "adjacent" and (item.left_term, item.right_term) == ("hotel", "room")
    )
    assert ("hotel", "room") not in sentence_pairs
    assert block_pair.frequency == 1
    assert block_pair.page_counts == (("page-one", 1),)
    assert block_pair.section_ids == ("s1",)
    assert block_pair.boundary_scope == "paragraph"


def test_cooccurrence_uses_bounded_windows_and_canonical_pairs():
    structures, languages, facts = _records()
    terms = ["restaurant", *(f"filler{i}" for i in range(12)), "automation"]
    tokens = tuple(
        TokenOccurrence(None, index, term, term, index * 10, index * 10 + len(term), sentence_order=0, block_order=0, zone="main")
        for index, term in enumerate(terms)
    )
    page = replace(languages[0], tokens=tokens)

    result = analyze_corpus(structures[:1], (page,), facts[:1])

    assert not any(
        {item.left_term, item.right_term} == {"automation", "restaurant"}
        for item in result.cooccurrences
    )


def test_marks_aggregates_partial_when_page_extraction_errors_exist():
    structures, languages, facts = _records()
    structures = (replace(structures[0], extraction_errors=("bad JSON-LD",)), structures[1])
    languages = languages[:2]
    facts = (replace(facts[0], extraction_errors=("parse warning",)), facts[1])

    result = analyze_corpus(structures[:2], languages, facts)

    statuses = dict(result.operation_statuses)
    assert statuses["format_prevalence"] == "partial"
    assert statuses["exact_fact_candidate_recurrence"] == "partial"


def test_does_not_merge_candidates_by_normalized_or_fuzzy_text():
    structures, languages, facts = _records()
    facts_two = replace(facts[1], candidates=(replace(facts[1].candidates[0], text="20 zl"),))

    result = analyze_corpus(structures, languages, (facts[0], facts_two, facts[2]))

    assert [item.text for item in result.candidate_recurrence] == ["20 zł", "20 zl"]
    assert all(len(item.page_ids) == 1 for item in result.candidate_recurrence)


def test_deduplicates_same_query_source_across_serp_ranks_per_page():
    structures, languages, facts = _records()
    second_rank = replace(SOURCE, serp_rank=2)
    languages = (replace(languages[0], sources=(SOURCE, second_rank)), *languages[1:])

    result = analyze_corpus(structures, languages, facts)

    assert result.query_coverage[0].source_page_ids == ("page-one", "page-two", "page-failed")
    assert result.query_coverage[0].occurrence_count == 2


def test_rejects_mismatched_page_ids_before_aggregation():
    structures, languages, facts = _records()

    with pytest.raises(ValueError, match="same page IDs in the same order"):
        analyze_corpus(structures, languages[::-1], facts)
