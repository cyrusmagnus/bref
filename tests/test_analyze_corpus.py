from dataclasses import replace

import pytest

from bref.analyze.corpus import analyze_corpus
from bref.analyze.facts import FactCandidate, FactsPage
from bref.analyze.language import (
    LanguagePage,
    NgramFrequency,
    QueryMatch,
    QueryOccurrence,
    TokenOccurrence,
    TokenQueryMatch,
)
from bref.analyze.structure import BlockObservation, StructurePage
from bref.fetch.input import SerpSource

SOURCE = SerpSource("cluster-a", "casino бонус", "pl", "pl", 1, 1)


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
    assert result.content_overlaps[0].shared_terms == ("hotel",)
    assert dict(result.operation_statuses)["lexical_statistics"] == "computed"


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
