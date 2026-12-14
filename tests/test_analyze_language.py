from bref.analyze.ingest import IngestedPage
from bref.analyze.language import analyze_language
from bref.analyze.structure import extract_structure
from bref.fetch.input import SerpSource


def _page(page_id, html, *, status="success", language="pl", error=None, sources=None):
    return IngestedPage(
        page_id=page_id,
        url=f"https://example.com/{page_id}",
        final_url=None,
        html_path=f"data/html/{page_id}.html",
        html=html,
        sources=sources or (SerpSource("cluster-a", "wyszukiwane slowa", "pl", language, 1, 4),),
        fetch_status=status,
        fetch_attempts=1,
        fetch_error=error,
        ingest_error=None,
    )


def test_keeps_input_order_and_source_provenance():
    first = _page("page-first", "<p>First page</p>", language="pl")
    second = _page("page-second", "<p>Second page</p>", language="en")
    structures = [extract_structure(second), extract_structure(first)]

    results = analyze_language([first, second], structures)

    assert [result.page_id for result in results] == ["page-first", "page-second"]
    assert results[0].sources == first.sources
    assert results[1].sources == second.sources
    assert results[0].query_languages == ("pl",)
    assert results[1].query_languages == ("en",)


def test_extracts_visible_text_metrics_by_section_without_exporting_text():
    page = _page(
        "page-text",
        """<html><head><title>metadata</title><style>hidden css</style></head>
        <body>Intro<h1>Overview</h1><p>Hello <b>world</b>!</p>
        <script>hidden script</script><h2>Next</h2><p>Привет</p></body></html>""",
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.analysis_status == "complete"
    assert result.character_count == 37
    assert result.paragraph_count == 2
    assert [(item.heading_order, item.character_count, item.paragraph_count) for item in result.sections] == [
        (None, 5, 0),
        (0, 21, 1),
        (1, 11, 1),
    ]
    assert "metadata" not in repr(result)
    assert "hidden css" not in repr(result)
    assert "hidden script" not in repr(result)
    assert not hasattr(result, "text")


def test_page_declared_language_takes_precedence_over_query_language():
    page = _page("page-language", '<html lang="en"><body><p>Hello</p></body></html>', language="pl")

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_languages == ("pl",)
    assert result.language_code == "en"
    assert result.language_status == "declared"


def test_detects_language_tokenizes_and_lemmatizes_with_page_language():
    source = SerpSource("cluster-a", "hotel are welcome", "us", "pl", 1, 1)
    page = _page(
        "page-lexical",
        "<html lang='pl'><body><p>Hotels offer rooms. The hotels are welcoming travelers. Travelers book rooms.</p></body></html>",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.declared_language == "pl"
    assert result.language_code == "en"
    assert result.language_status == "detected"
    assert 0.25 <= result.language_confidence <= 1
    assert result.token_count == 11
    assert result.unique_token_count == 8
    assert result.sections[0].token_count == 11
    assert result.sections[0].unique_token_count == 8
    assert result.sections[0].lexical_diversity == 8 / 11
    assert sum(item.count for item in result.lemma_frequencies) == 11
    assert any(item.term == "hotel" and item.count == 2 for item in result.lemma_frequencies)
    assert dict(result.operation_statuses)["tokenization"] == "computed"
    assert dict(result.operation_statuses)["lemmatization"] == "computed"
    assert result.token_query_matches[0].lemma_occurrence_count == 1
    assert any(item.term == "hotel be welcome" and item.n == 3 for item in result.ngram_frequencies)


def test_empty_lexical_input_retains_zero_match_results():
    page = _page("page-numeric", "<html lang='en'><body>1234567890</body></html>")

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.token_count == 0
    assert result.token_query_matches[0].token_occurrence_count == 0
    assert result.token_query_matches[0].lemma_occurrence_count == 0


def test_detects_unsupported_language_without_fabricating_tokens():
    page = _page(
        "page-japanese",
        "<html lang='ja'><body>これは日本語の文章です。東京で新しいホテルを予約します。日本語の内容を分析します。</body></html>",
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.language_code == "ja"
    assert result.language_status == "declared"
    assert result.tokens is None
    assert result.token_count is None
    assert dict(result.operation_statuses)["tokenization"] == "unsupported_language"


def test_reports_explicit_status_for_supported_and_unsupported_operations():
    page = _page("declared", "<html lang='pl'><body>treść</body></html>")

    result = analyze_language([page], [extract_structure(page)])[0]

    statuses = dict(result.operation_statuses)
    assert statuses["text_metrics"] == "computed"
    assert statuses["exact_surface_query_match"] == "computed"
    assert statuses["tokenization"] == "computed"
    assert statuses["lemmatization"] == "computed"
    assert statuses["ngrams"] == "computed"


def test_missing_page_language_does_not_fall_back_to_query_language():
    page = _page("page-no-language", "<html><body><p>1234567890</p></body></html>", language="pl")

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_languages == ("pl",)
    assert result.language_code is None
    assert result.language_status == "undetermined"


def test_matches_each_source_query_with_bounded_section_context():
    sources = (
        SerpSource("cluster-a", " HELLO   WORLD ", "us", "pl", 1, 4),
        SerpSource("cluster-b", "bonjour", "fr", "fr", 1, 2),
    )
    page = _page(
        "page-matches",
        """<html lang="en"><body><h1>Title</h1>
        <p>Hello world; hello world.</p><h2>Other</h2><p>HELLO WORLD</p>
        <script>hello world</script></body></html>""",
        sources=sources,
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert [match.source for match in result.query_matches] == list(sources)
    assert result.query_matches[0].occurrence_count == 3
    assert [item.section_order for item in result.query_matches[0].occurrences] == [0, 0, 1]
    assert all(len(item.context) <= 160 for item in result.query_matches[0].occurrences)
    assert all("hello world" in item.context.casefold() for item in result.query_matches[0].occurrences)
    assert result.query_matches[1].occurrence_count == 0
    assert result.query_matches[1].occurrences == ()
    assert all("<script>" not in item.context for item in result.query_matches[0].occurrences)


def test_caps_contexts_without_capping_total_query_occurrences():
    source = SerpSource("cluster-a", "term", "pl", "pl", 1, 1)
    page = _page("page-many-matches", "<p>" + "term " * 8 + "</p>", sources=(source,))

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_matches[0].occurrence_count == 8
    assert len(result.query_matches[0].occurrences) == 5


def test_handles_unclosed_html_and_leaves_source_html_unchanged():
    html = "<html><body><h2>Section<p>Open"
    page = _page("page-unclosed", html)

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.character_count == 12
    assert result.paragraph_count == 1
    assert [(item.heading_order, item.character_count, item.paragraph_count) for item in result.sections] == [
        (0, 12, 1),
    ]
    assert page.html == html
    assert not hasattr(result, "html")


def test_retains_failed_and_unavailable_pages_without_fabricated_metrics():
    failed = _page("page-failed", None, status="failed", error="TimeoutException")
    missing_html = _page("page-missing", None)
    structures = [extract_structure(failed), extract_structure(missing_html)]

    failed_result, missing_result = analyze_language([failed, missing_html], structures)

    assert failed_result.analysis_status == "failed"
    assert failed_result.fetch_error == "TimeoutException"
    assert failed_result.character_count is None
    assert failed_result.paragraph_count is None
    assert dict(failed_result.operation_statuses)["text_metrics"] == "unavailable"
    assert dict(failed_result.operation_statuses)["tokenization"] == "unavailable"
    assert missing_result.analysis_status == "unavailable"
    assert missing_result.character_count is None
    assert missing_result.paragraph_count is None
