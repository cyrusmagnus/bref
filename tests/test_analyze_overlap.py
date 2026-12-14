from bref.analyze.document import build_document
from bref.analyze.ingest import IngestedPage
from bref.analyze.overlap import fuzzy_fragment_overlaps


def _document(page_id: str, text: str):
    page = IngestedPage(
        page_id=page_id,
        url=f"https://example.com/{page_id}",
        final_url=None,
        html_path=f"data/html/{page_id}.html",
        html=f"<html><body><p>{text}</p></body></html>",
        sources=(),
        fetch_status="success",
        fetch_attempts=1,
        fetch_error=None,
        ingest_error=None,
    )
    return build_document(page)


def test_fuzzy_overlap_returns_cross_page_near_duplicate_with_provenance():
    documents = (
        _document("page-one", "A practical guide to durable product design and maintenance."),
        _document("page-two", "A practical guide to durable product design and maintenanc."),
    )

    overlaps = fuzzy_fragment_overlaps(documents)

    assert len(overlaps) == 1
    overlap = overlaps[0]
    assert overlap.page_ids == ("page-one", "page-two")
    assert len(overlap.fragment_ids) == 2
    assert overlap.similarity_value > 95
    assert overlap.comparison_method == "rapidfuzz.fuzz.ratio"
    assert overlap.candidate_method == "shared_character_3gram"
    assert overlap.threshold == 85


def test_fuzzy_overlap_ignores_exact_repeats_and_same_page_pairs():
    documents = (
        _document("page-one", "A sufficiently long sentence with stable evidence."),
        _document("page-two", "A sufficiently long sentence with stable evidence."),
    )

    assert fuzzy_fragment_overlaps(documents) == ()
