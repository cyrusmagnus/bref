from bref.analyze.document import build_document
from bref.analyze.ingest import IngestedPage
from bref.analyze.language import analyze_language, find_kwic
from bref.analyze.research import _keyphrase_artifacts
from bref.analyze.structure import extract_structure


def _page(language: str, text: str) -> IngestedPage:
    page_id = f"keyphrase-{language}"
    return IngestedPage(
        page_id=page_id,
        url=f"https://example.com/{page_id}",
        final_url=None,
        html_path=f"data/html/{page_id}.html",
        html=f'<html lang="{language}"><body><main><p>{text}</p></main></body></html>',
        sources=(),
        fetch_status="success",
        fetch_attempts=1,
        fetch_error=None,
        ingest_error=None,
    )


def test_yake_candidates_are_boundary_safe_and_link_to_kwic_occurrences(monkeypatch):
    import bref.analyze.language as language_module

    monkeypatch.setattr(
        language_module, "_identify_language",
        lambda _text, _declared: ("en", "detected", "test", 1.0),
    )
    page = _page(
        "en",
        "Durable product design improves durable product design for modern teams.",
    )
    document = build_document(page)
    language = analyze_language(
        [page], [extract_structure(page, document)], [document]
    )[0]

    candidates, statuses = _keyphrase_artifacts((language,), (document,), 10)

    assert statuses[0]["status"] == "computed"
    assert candidates
    candidate = next(item for item in candidates if item["scope"] == "page")
    occurrences = find_kwic(
        language, candidate["phrase"], representation="surface", document_text=document.text
    )
    assert candidate["method"] == "yake.KeywordExtractor"
    assert candidate["score_direction"] == "lower_is_better"
    assert candidate["occurrence_count"] == len(occurrences) > 0
    assert candidate["occurrence_ids"] == tuple(item.occurrence_id for item in occurrences)
    assert candidate["parameters"]["n"] == 5


def test_yake_reports_unsupported_stopword_language_without_fallback():
    page = _page("ko", "한국어 문장을 분석합니다.")
    document = build_document(page)
    language = analyze_language(
        [page], [extract_structure(page, document)], [document]
    )[0]

    candidates, statuses = _keyphrase_artifacts((language,), (document,), 10)

    assert candidates == []
    assert statuses[0]["status"] == "unsupported_language"
    assert statuses[0]["reason"] == "no_language_specific_yake_stopwords"
