from itertools import pairwise

import pytest

from bref.analyze.document import build_document
from bref.analyze.ingest import IngestedPage
from bref.analyze.language import analyze_language, find_kwic, find_kwic_many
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


def test_align_tokens_skips_unmatched_form_and_preserves_later_source_coordinates():
    from bref.analyze.language import _align_tokens

    text = "alpha beta gamma"

    aligned = _align_tokens(text, ["alpha", "unexpected", "gamma"])

    assert aligned == [("alpha", 0, 5), ("gamma", 11, 16)]
    assert all(text[start:end] == form for form, start, end in aligned)


def test_tokenizer_recovers_uncovered_source_words_from_fallback(monkeypatch):
    from bref.analyze import language

    monkeypatch.setattr(language, "_grapheme_fallback_tokens", lambda _: ["alpha", "unexpected", "gamma"])

    tokens = language._tokenize_with_offsets("alpha beta gamma", "en")

    assert tokens == [("alpha", 0, 5), ("beta", 6, 10), ("gamma", 11, 16)]


def test_mixed_script_segments_select_specialized_tokenizers():
    from bref.analyze.language import _script_runs, _tokenize_with_offsets

    text = "Russian 人工智能 English"

    runs = _script_runs(text, "ru")
    tokens = _tokenize_with_offsets(text, "ru")

    assert any(adapter == "zh" for _, _, adapter in runs)
    assert all(text[start:end] == form for form, start, end in tokens)
    assert len(tokens) < len(text)


def test_align_tokens_preserves_monotonic_repeated_and_combining_source_spans():
    from bref.analyze.language import _align_tokens

    text = "cafe\u0301 café cafe\u0301"

    aligned = _align_tokens(text, ["café", "café", "café"])

    assert [text[start:end] for _, start, end in aligned] == ["cafe\u0301", "café", "cafe\u0301"]
    assert all(left[2] <= right[1] for left, right in pairwise(aligned))


def test_kwic_returns_every_surface_and_lemma_occurrence_with_source_context():
    page = _page(
        "kwic",
        "<html lang='en'><p>running running runner</p></html>",
        language="en",
        sources=(),
    )
    document = build_document(page)
    structure = extract_structure(page, document)
    language = analyze_language([page], [structure], [document])[0]

    surface = find_kwic(language, "RUNNING")
    lemma = find_kwic(language, "run", representation="lemma")

    assert len(surface) == 2
    assert [item.raw_match for item in surface] == ["running", "running"]
    assert all("running" in item.context for item in surface)
    assert len(lemma) == 2
    assert [item.document_char_start for item in lemma] == [0, 8]
    assert len({item.occurrence_id for item in lemma}) == 2


def test_kwic_matches_token_phrases_and_keeps_canonical_surface_context():
    page = _page(
        "kwic-phrase",
        "<html lang='en'><p>Running runner. Running runner</p></html>",
        language="en",
    )
    document = build_document(page)
    language = analyze_language(
        [page], [extract_structure(page, document)], [document]
    )[0]

    matches = find_kwic(language, "running runner", document_text=document.text)

    assert len(matches) == 2
    assert [match.raw_match for match in matches] == ["Running runner", "Running runner"]
    assert all(match.document_char_end - match.document_char_start == len(match.raw_match) for match in matches)
    assert len({match.occurrence_id for match in matches}) == 2


def test_kwic_many_matches_single_term_results_without_losing_occurrences():
    page = _page(
        "kwic-many",
        "<html lang='en'><p>Running runner. Running runner</p></html>",
        language="en",
    )
    document = build_document(page)
    language = analyze_language(
        [page], [extract_structure(page, document)], [document]
    )[0]
    terms = ("running", "running runner", "RUNNING")

    many = find_kwic_many(language, terms, document_text=document.text)

    assert many["running"] == find_kwic(language, "running", document_text=document.text)
    assert many["running runner"] == find_kwic(language, "running runner", document_text=document.text)
    assert many["RUNNING"] == find_kwic(language, "RUNNING", document_text=document.text)
    assert len(many["running"]) == 2
    assert len(many["running runner"]) == 2
    assert [item.raw_match for item in many["running runner"]] == [
        "Running runner", "Running runner"
    ]
    assert len({item.occurrence_id for item in many["running"]}) == 2


def test_kwic_rejects_unknown_representation():
    page = _page("kwic-invalid", "<p>hello</p>")
    document = build_document(page)
    language = analyze_language(
        [page], [extract_structure(page, document)], [document]
    )[0]

    with pytest.raises(ValueError, match="representation"):
        find_kwic(language, "hello", representation="unknown")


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


def test_separates_adjacent_link_text_before_language_analysis():
    page = _page(
        "page-adjacent-links",
        "<html lang='en'><body><nav><a>menu</a><a>solutions</a></nav>"
        "<p>Restaurants use software to manage their daily business operations.</p></body></html>",
        language="en",
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert {token.form.casefold() for token in result.tokens} >= {"menu", "solutions"}
    assert all(token.form.casefold() != "menusolutions" for token in result.tokens)


def test_token_offsets_resolve_to_canonical_document_and_fragment():
    page = _page(
        "page-token-evidence",
        "<html lang='en'><main><h1>Title</h1><p>same same</p><p>same</p></main></html>",
        language="en",
    )
    document = build_document(page)

    result = analyze_language([page], [extract_structure(page)], [document])[0]

    same_tokens = [token for token in result.tokens if token.form == "same"]
    assert len(same_tokens) == 3
    assert len({token.document_char_start for token in same_tokens}) == 3
    for token in same_tokens:
        assert document.text[token.document_char_start:token.document_char_end] == token.form
        assert token.fragment_id is not None
        assert token.section_id is not None
        assert token.zone == "main"


def test_token_offsets_use_python_code_points_with_unicode_and_emoji():
    page = _page(
        "page-unicode-offsets",
        "<html lang='en'><body><p>cafe\u0301 😀 17</p></body></html>",
        language="en",
    )
    document = build_document(page)

    result = analyze_language([page], [extract_structure(page)], [document])[0]

    for token in result.tokens:
        assert document.text[token.document_char_start:token.document_char_end] == token.form
    number = next(token for token in result.tokens if token.form == "17")
    assert document.text[number.document_char_start - 1] == " "


def test_preserves_typed_source_token_stream_including_currency_and_punctuation():
    page = _page(
        "page-source-tokens",
        "<html lang='en'><body><p>Price: $20 — 5% café.</p></body></html>",
        language="en",
    )

    document = build_document(page)
    result = analyze_language([page], [extract_structure(page, document)], [document])[0]

    forms = [token.form for token in result.source_tokens]
    kinds = {token.form: token.token_kind for token in result.source_tokens}
    assert forms == ["Price", ":", "$", "20", "—", "5", "%", "café", "."]
    assert kinds["$"] == "currency"
    assert kinds["20"] == "number"
    assert kinds["—"] == "punctuation"
    assert kinds["café"] == "word"
    for token in result.source_tokens:
        assert page.html
        assert token.document_char_start is not None
        assert token.document_char_end is not None
        assert document.text[token.document_char_start:token.document_char_end] == token.form


def test_matches_unordered_query_terms_inside_a_sentence_without_crossing_blocks():
    source = SerpSource("cluster-a", "hotel room", "us", "en", 1, 1)
    page = _page(
        "page-unordered-query",
        "<html lang='en'><body><p>Room hotel</p><p>Hotel only</p></body></html>",
        language="en",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    match = result.token_query_matches[0]
    assert match.token_occurrence_count == 0
    assert match.unordered_occurrence_count == 1
    assert match.unordered_occurrences[0].match_type == "unordered_token_window"
    assert match.unordered_occurrences[0].raw_match.casefold() == "room hotel"


def test_preserves_numeric_tokens_in_query_matches_and_ngrams():
    source = SerpSource("cluster-a", "SEO 2027", "us", "en", 1, 1)
    page = _page(
        "page-numeric-query",
        "<html lang='en'><body><p>SEO 2027 trends</p></body></html>",
        language="en",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert [token.form for token in result.tokens] == ["SEO", "2027", "trends"]
    assert result.query_matches[0].occurrence_count == 1
    assert result.token_query_matches[0].token_occurrence_count == 1
    token_occurrence = next(
        item for item in result.token_query_matches[0].occurrences
        if item.match_type == "exact_token"
    )
    document = build_document(page)
    assert token_occurrence.page_id == page.page_id
    assert token_occurrence.query_id is not None
    assert token_occurrence.occurrence_id is not None
    assert document.text[token_occurrence.document_char_start:token_occurrence.document_char_end] == "SEO 2027"
    assert token_occurrence.raw_match == "SEO 2027"
    assert token_occurrence.fragment_id is not None
    assert any(
        item.term == "seo 2027" and item.representation == "surface"
        for item in result.ngram_frequencies
    )
    assert not any(
        item.term == "seo 2027" and item.representation == "lemma"
        for item in result.ngram_frequencies
    )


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


def test_numeric_only_content_retains_number_without_matching_word_queries():
    page = _page("page-numeric", "<html lang='en'><body>1234567890</body></html>")

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.token_count == 1
    assert result.tokens[0].form == "1234567890"
    assert result.tokens[0].token_kind == "number"
    assert result.token_query_matches[0].token_occurrence_count == 0
    assert result.token_query_matches[0].lemma_occurrence_count == 0


def test_unicode_fallback_tokenizes_multiple_scripts_without_lemmas(monkeypatch):
    import bref.analyze.language as language_module

    samples = (
        ("ja", "日本語の文章を読みます。", "日"),
        ("zh", "中文内容进行分析。", "中"),
        ("ar", "النص العربي قابل للتحليل", "النص"),
        ("ko", "한국어 문장을 분석합니다.", "한"),
        ("th", "ภาษาไทยสำหรับการวิเคราะห์", "ภ"),
    )
    for language, text, expected in samples:
        monkeypatch.setattr(
            language_module, "_identify_language",
            lambda _text, _declared: ("xx", "detected", "test", 1.0),
        )
        page = _page(language, f"<html><body><p>{text}</p></body></html>")

        result = analyze_language([page], [extract_structure(page)])[0]

        assert any(expected in token.form for token in result.tokens), language
        assert all(token.lemma is None for token in result.tokens)
        assert dict(result.operation_statuses)["tokenization"] in {"computed", "partial"}
        if dict(result.operation_statuses)["tokenization"] == "partial":
            assert result.tokenization_warnings
        assert result.analysis_status in {"complete", "partial"}
        assert result.token_offset_basis == "normalized_text_within_section"
        if language == "ar":
            assert result.tokenizer_method == "simplemma.simple_tokenizer"
            assert result.segmentation_quality_status == "baseline"
            assert result.token_unit == "word"
        else:
            expected_method = {
                "ja": "tinysegmenter.TinySegmenter.tokenize",
                "zh": "jieba.tokenize",
                "ko": "kiwipiepy.Kiwi.tokenize",
                "th": "pythainlp.newmm",
            }[language]
            assert expected_method in result.tokenizer_method
            assert result.segmentation_quality_status in {"fallback", "mixed_script_word_segmentation"}


def test_uses_language_specific_word_segmenters_with_canonical_offsets(monkeypatch):
    import bref.analyze.language as language_module

    samples = (
        ("zh", "餐厅自动化系统", ("餐厅", "自动化", "系统"), "jieba.tokenize"),
        (
            "ja", "東京都に行く", ("東京都", "に", "行く"),
            "tinysegmenter.TinySegmenter.tokenize",
        ),
        (
            "ko", "한국어 자연어 처리", ("한국어", "자연어", "처리"),
            "kiwipiepy.Kiwi.tokenize",
        ),
        ("th", "ฉันกินข้าว", ("ฉัน", "กินข้าว"), "pythainlp.newmm"),
    )
    for language, text, expected, method in samples:
        monkeypatch.setattr(
            language_module, "_identify_language",
            lambda _text, _declared, code=language: (code, "detected", "test", 1.0),
        )
        page = _page(language, f"<html><body><p>{text}</p></body></html>", language=language)
        document = build_document(page)

        result = analyze_language([page], [extract_structure(page, document)], [document])[0]

        assert tuple(token.form for token in result.tokens) == expected
        assert result.tokenizer_method == method
        assert result.tokenizer_version is not None
        assert result.token_unit == "word"
        for token in result.tokens:
            assert document.text[token.document_char_start:token.document_char_end] == token.form


def test_grapheme_fallback_preserves_words_in_mixed_script_tokens():
    page = _page(
        "page-mixed-script",
        "<html><body><p>SEO日本語分析</p></body></html>",
    )

    result = analyze_language([page], [extract_structure(page)])[0]
    forms = [token.form for token in result.tokens]

    assert "SEO" in forms
    assert not {"S", "E", "O"}.intersection(forms)
    assert result.token_unit == "mixed"


def test_language_detection_prioritizes_main_content_over_navigation(monkeypatch):
    import bref.analyze.language as language_module

    page = _page(
        "page-language-zones",
        "<html lang='en'><nav><p>Navigation menu links and header content.</p></nav>"
        "<main><p>Main article text.</p></main></html>",
        language="en",
    )
    observed = []
    monkeypatch.setattr(
        language_module,
        "_identify_language",
        lambda text, declared: (observed.append(text) or "en", "detected", "test", 1.0),
    )

    analyze_language([page], [extract_structure(page)])[0]

    assert observed == ["Main article text."]


def test_detects_unsupported_language_without_fabricating_tokens():
    page = _page(
        "page-japanese",
        "<html lang='ja'><body>これは日本語の文章です。東京で新しいホテルを予約します。日本語の内容を分析します。</body></html>",
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.language_code == "ja"
    assert result.language_status == "declared"
    assert result.tokens
    assert result.token_count == len(result.tokens)
    assert all(token.lemma is None for token in result.tokens)
    assert result.term_frequencies
    assert result.ngram_frequencies
    assert dict(result.operation_statuses)["tokenization"] == "computed"
    assert dict(result.operation_statuses)["lemmatization"] == "unsupported_language"
    assert dict(result.operation_statuses)["ngrams"] == "computed"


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


def test_surface_query_matching_normalizes_each_block_line_once(monkeypatch):
    from bref.analyze import language as language_module

    page = _page("query-cache", "<html lang='en'><body><p>hotel room</p></body></html>", language="en")
    document = build_document(page)
    block = next(item for item in document.fragments if item.kind == "paragraph")
    sources = (
        (SerpSource("cluster-a", "hotel", "us", "en", 1, 1), "serp_provenance"),
        (SerpSource("cluster-a", "room", "us", "en", 1, 2), "cluster_query"),
    )
    tokens = (
        language_module.TokenOccurrence(None, 0, "hotel", "hotel", 0, 5,
                                        document_char_start=block.char_start,
                                        document_char_end=block.char_start + 5),
        language_module.TokenOccurrence(None, 1, "room", "room", 6, 10,
                                        document_char_start=block.char_start + 6,
                                        document_char_end=block.char_start + 10),
    )
    calls = 0
    token_iterations = 0

    class CountingTokens(tuple):
        def __iter__(self):
            nonlocal token_iterations
            token_iterations += 1
            return super().__iter__()

    normalize = language_module._normalize_with_offsets

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return normalize(*args, **kwargs)

    monkeypatch.setattr(language_module, "_normalize_with_offsets", counted)
    section_order = next(
        (section.order for section in document.sections if section.section_id == block.section_id),
        None,
    )
    matches = language_module._match_queries(
        page.page_id, document.text, sources, {section_order: [block]}, CountingTokens(tokens)
    )

    assert [match.occurrence_count for match in matches] == [1, 1]
    assert [match.occurrences[0].token_start for match in matches] == [0, 1]
    assert calls == 1
    assert token_iterations == 1


def test_exact_surface_query_match_does_not_match_inside_longer_words():
    source = SerpSource("cluster-a", "hotel", "us", "en", 1, 1)
    page = _page(
        "page-query-boundaries",
        "<html lang='en'><body><p>hotel hotels hotelization.</p></body></html>",
        language="en",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_matches[0].occurrence_count == 1
    occurrence = result.query_matches[0].occurrences[0]
    document = build_document(page)
    assert occurrence.context.endswith("hotel hotels hotelization.")
    assert occurrence.match_type == "case_insensitive_surface"
    assert occurrence.raw_match == "hotel"
    assert document.text[occurrence.document_char_start:occurrence.document_char_end] == "hotel"
    assert occurrence.fragment_id is not None
    assert occurrence.query_id is not None
    assert occurrence.occurrence_id is not None


def test_ngram_size_is_configurable_up_to_five():
    page = _page(
        "page-fivegram",
        "<html lang='en'><body><p>one two three four five</p></body></html>",
        language="en",
    )

    default_result = analyze_language([page], [extract_structure(page)])[0]
    two_gram_result = analyze_language(
        [page], [extract_structure(page)], max_ngram_size=2
    )[0]

    assert any(item.n == 5 and item.term == "one two three four five" for item in default_result.ngram_frequencies)
    assert all(item.n <= 2 for item in two_gram_result.ngram_frequencies)


@pytest.mark.parametrize("text", ["1.5 product version", "8.3 release", "3.14 pi", "1С 8.3", "ISO 14001"])
def test_decimal_and_version_periods_do_not_split_ngrams(text):
    page = _page("decimal-periods", f"<html lang='en'><body><p>{text}</p></body></html>", language="en")

    result = analyze_language([page], [extract_structure(page)])[0]

    assert len({token.sentence_order for token in result.tokens}) == 1


def test_ngrams_do_not_cross_sentence_boundaries():
    page = _page(
        "page-sentence-boundaries",
        "<html lang='en'><body><p>Red fox. Blue bird.</p></body></html>",
        language="en",
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    ngrams = {item.term for item in result.ngram_frequencies}
    assert "fox blue" not in ngrams
    assert "red fox" in ngrams
    assert "blue bird" in ngrams


def test_ngrams_do_not_cross_list_items_or_table_cells():
    page = _page(
        "page-structured-boundaries",
        "<html lang='en'><body><ul><li>red fox</li><li>blue bird</li></ul>"
        "<p>black cat<br>white dog</p>"
        "<table><tr><td>green tree</td><td>yellow flower</td></tr></table></body></html>",
        language="en",
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    ngrams = {item.term for item in result.ngram_frequencies}
    assert "fox blue" not in ngrams
    assert "tree yellow" not in ngrams
    assert "cat white" not in ngrams


def test_analyzes_cluster_queries_beyond_page_serp_provenance():
    page_source = SerpSource("cluster-a", "restaurant software", "us", "en", 1, 1)
    other_source = SerpSource("cluster-a", "restaurant management", "us", "en", 1, 2)
    page = _page(
        "page-query-cluster",
        "<html lang='en'><body><p>Restaurant management software for operators.</p></body></html>",
        language="en",
        sources=(page_source,),
    )

    result = analyze_language(
        [page], [extract_structure(page)], research_queries=(page_source, other_source)
    )[0]

    assert [match.source.query for match in result.query_matches] == [
        "restaurant software", "restaurant management",
    ]
    assert [match.match_scope for match in result.query_matches] == [
        "serp_provenance", "cluster_query",
    ]
    assert result.query_matches[1].occurrence_count == 1
    assert result.token_query_matches[1].token_occurrence_count == 1


def test_token_queries_do_not_match_across_independent_fragments():
    source = SerpSource("cluster-a", "red fox", "us", "en", 1, 1)
    page = _page(
        "page-query-boundary",
        "<html lang='en'><body><p>red</p><p>fox</p></body></html>",
        language="en",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.token_query_matches[0].token_occurrence_count == 0
    assert result.query_matches[0].occurrence_count == 0


def test_surface_query_does_not_cross_nested_list_items():
    source = SerpSource("cluster-a", "red fox", "us", "en", 1, 1)
    page = _page(
        "page-nested-list-query",
        "<html lang='en'><body><ul><li>red<ul><li>fox</li></ul></li></ul></body></html>",
        language="en",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_matches[0].occurrence_count == 0
    assert result.token_query_matches[0].token_occurrence_count == 0


def test_generic_container_query_does_not_cross_sibling_blocks():
    source = SerpSource("cluster-a", "red fox", "us", "en", 1, 1)
    page = _page(
        "page-generic-query-boundary",
        "<html lang='en'><body><div>red</div><div>fox</div></body></html>",
        language="en",
        sources=(source,),
    )

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_matches[0].occurrence_count == 0
    assert result.token_query_matches[0].token_occurrence_count == 0


def test_matches_each_source_query_with_complete_occurrence_contexts():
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


def test_preserves_every_query_occurrence_context():
    source = SerpSource("cluster-a", "term", "pl", "pl", 1, 1)
    page = _page("page-many-matches", "<p>" + "term " * 8 + "</p>", sources=(source,))

    result = analyze_language([page], [extract_structure(page)])[0]

    assert result.query_matches[0].occurrence_count == 8
    assert len(result.query_matches[0].occurrences) == 8
    assert len(result.token_query_matches[0].occurrences) == 8
    assert all(item.match_type == "exact_token" for item in result.token_query_matches[0].occurrences)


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
