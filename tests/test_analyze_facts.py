from dataclasses import replace

import pytest

from bref.analyze.document import build_document
from bref.analyze.facts import analyze_facts
from bref.analyze.ingest import IngestedPage
from bref.analyze.language import analyze_language
from bref.analyze.structure import extract_structure
from bref.fetch.input import SerpSource


def _page(page_id, html, *, status="success", language="ru", error=None, sources=None):
    return IngestedPage(
        page_id=page_id,
        url=f"https://example.com/{page_id}",
        final_url=None,
        html_path=f"data/html/{page_id}.html",
        html=html,
        sources=sources or (SerpSource("cluster-a", "поисковый запрос", "ru", language, 1, 1),),
        fetch_status=status,
        fetch_attempts=1,
        fetch_error=error,
        ingest_error=None,
    )


def _analyze(*pages):
    return analyze_facts(pages, [extract_structure(page) for page in pages])


def test_preserves_input_order_provenance_and_failed_pages():
    source = SerpSource("cluster-b", "query", "us", "en", 2, 5)
    success = _page("page-success", "<p>Published in 2024.</p>", sources=(source,))
    failed = _page("page-failed", None, status="failed", error="TimeoutException")

    successful_result, failed_result = _analyze(success, failed)

    assert [item.page_id for item in (successful_result, failed_result)] == [
        "page-success", "page-failed",
    ]
    assert successful_result.sources == (source,)
    assert successful_result.fetch_status == "success"
    assert successful_result.candidates
    assert failed_result.sources == failed.sources
    assert failed_result.fetch_status == "failed"
    assert failed_result.fetch_error == "TimeoutException"
    assert failed_result.analysis_status == "failed"
    assert failed_result.candidates == ()


def test_pairs_structure_records_by_page_id_not_list_position():
    first = _page("page-first", "<p>First 10</p>")
    second = _page("page-second", "<p>Second 20</p>")
    first_structure = extract_structure(first)
    second_structure = replace(extract_structure(second), extraction_errors=("second-only",))

    first_result, second_result = analyze_facts(
        [first, second], [second_structure, first_structure]
    )

    assert first_result.extraction_errors == ()
    assert second_result.extraction_errors == ("second-only",)


def test_does_not_merge_numbers_from_adjacent_independent_links():
    page = _page("page-adjacent-numbers", "<p><a>10</a><a>20</a></p>")

    result = _analyze(page)[0]

    assert [candidate.text for candidate in result.candidates] == ["10", "20"]


@pytest.mark.parametrize(("value", "expected_currency", "expected_number"), [
    ("1500 KZT", "KZT", "1500"),
    ("250 AED", "AED", "250"),
    ("2 500 000 ₸", "KZT", "2500000"),
    ("₹1500", "INR", "1500"),
    ("١٬٢٣٤٫٥٦", None, "1234.56"),
    ("1,5 млн рублей", "RUB", "1500000"),
    ("1.5 million USD", "USD", "1500000"),
    ("1 500 000 UZS", "UZS", "1500000"),
    ("€1.299,50", "EUR", "1299.5"),
])
def test_analyze_facts_extracts_complete_localized_values(value, expected_currency, expected_number):
    page = _page("localized-pipeline", f"<main><p>Price: {value}</p></main>")

    candidate = next(
        item for item in _analyze(page)[0].candidates
        if item.kind in {"price", "numeric"}
    )

    assert candidate.text == value
    assert candidate.currency == expected_currency
    assert candidate.normalized_value == expected_number
    assert candidate.document_char_start is not None
    assert candidate.document_char_end - candidate.document_char_start == len(value)
    assert candidate.context.endswith(value)


def test_analyze_facts_preserves_ambiguous_three_digit_decimal_separator():
    page = _page("ambiguous-grouping", "<main><p>Count 1,234</p></main>")

    candidate = next(item for item in _analyze(page)[0].candidates if item.text == "1,234")

    assert candidate.kind == "numeric"
    assert candidate.normalized_value is None
    assert candidate.normalization_status == "ambiguous"
    assert candidate.ambiguous is True


def test_recognizes_iso_currency_codes_and_arabic_indic_digits_without_guessing_codes():
    from bref.analyze.facts import _currency_code, _normalize_number

    assert _currency_code("1 250,50 AED") == "AED"
    assert _currency_code("2 500 000 KZT") == "KZT"
    assert _currency_code("123 XYZ") is None
    assert _normalize_number("١٬٢٣٤٫٥٦") == ("1234.56", False)
    assert _normalize_number("1,234") == (None, True)


def test_normalizes_unambiguous_currency_percentage_and_quantity_values():
    page = _page(
        "normalized-values",
        "<p>Costs 25 USD, tax 15%, weighs 2 kg.</p>",
    )

    candidates = _analyze(page)[0].candidates
    by_text = {candidate.text: candidate for candidate in candidates}

    assert by_text["25 USD"].normalized_value == "25"
    assert by_text["25 USD"].currency == "USD"
    assert by_text["25 USD"].normalization_status == "normalized"
    assert by_text["15%"].kind == "percentage"
    assert by_text["15%"].normalized_value == "15"
    assert by_text["2 kg"].unit == "kg"
    assert by_text["2 kg"].normalized_value == "2"


def test_normalizes_only_valid_iso_dates_and_preserves_ambiguous_date_values():
    page = _page(
        "iso-date-normalization",
        "<p>Valid 2024-06-18; invalid 2024-02-31; ambiguous 03/04/2024.</p>",
    )

    candidates = _analyze(page)[0].candidates
    by_text = {candidate.text: candidate for candidate in candidates}

    assert by_text["2024-06-18"].normalized_value == "2024-06-18"
    assert by_text["2024-06-18"].normalization_status == "normalized"
    assert by_text["2024-02-31"].normalized_value is None
    assert by_text["2024-02-31"].normalization_status == "invalid"
    assert by_text["03/04/2024"].normalized_value is None
    assert by_text["03/04/2024"].normalization_status == "ambiguous"
    assert by_text["03/04/2024"].ambiguous is True


def test_locale_date_spans_map_repeated_raw_candidates_to_each_source_range():
    page = _page(
        "repeated-locale-dates",
        "<p>15 février 2024; puis 15 février 2024.</p>",
        language="fr",
    )
    document = build_document(page)
    structure = extract_structure(page, document)
    language = analyze_language([page], [structure], [document])[0]

    result = analyze_facts([page], [structure], [language])[0]
    dates = [item for item in result.candidates if item.text == "15 février 2024"]

    assert len(dates) == 2
    assert all(
        document.text[item.document_char_start:item.document_char_end] == item.text
        for item in dates
    )
    assert dates[0].document_char_start < dates[1].document_char_start


def test_locale_date_candidates_never_guess_ambiguous_numeric_order():
    page = _page(
        "locale-ambiguous-date", "<p>Updated 03/04/2024.</p>", language="en"
    )
    structure = extract_structure(page)
    language = analyze_language([page], [structure])[0]

    result = analyze_facts([page], [structure], [language])[0]
    candidate = next(item for item in result.candidates if item.text == "03/04/2024")

    assert candidate.normalized_value is None
    assert candidate.normalization_status == "ambiguous"
    assert candidate.ambiguous is True


def test_extracts_numeric_ranges_and_normalizes_duration_units():
    page = _page("ranges", "<p>Costs €5–10 and takes 2 hours.</p>")

    candidates = _analyze(page)[0].candidates
    range_candidate = next(candidate for candidate in candidates if candidate.kind == "numeric_range")
    duration = next(candidate for candidate in candidates if candidate.kind == "duration")

    assert range_candidate.text == "€5–10"
    assert range_candidate.normalized_value == "5..10"
    assert range_candidate.currency == "EUR"
    assert duration.text == "2 hours"
    assert duration.normalized_value == "2"
    assert duration.unit == "h"


def test_ambiguous_currency_symbol_and_thousands_separator_are_not_guessed():
    page = _page("ambiguous-values", "<p>$1,234</p>")

    candidates = _analyze(page)[0].candidates
    price = next(candidate for candidate in candidates if candidate.kind == "price")

    assert price.currency is None
    assert price.normalized_value is None
    assert price.normalization_status == "ambiguous"
    assert price.ambiguous is True


def test_extracts_explicit_candidates_in_order_with_section_and_bounded_context():
    html = """<html><body>
    <h1>Offer</h1><p>Price $19.99; weight 5 kg; date 2024-06-18 at 14:30.</p>
    <p>They wrote “Great value”.</p>
    <script>price $100 and 99 kg</script><style>5 kg</style>
    <h2>Second</h2><p>Again, price $19.99.</p>
    </body></html>"""
    page = _page("page-candidates", html)

    result = _analyze(page)[0]

    assert [candidate.kind for candidate in result.candidates] == [
        "price", "quantity", "date_time", "date_time", "quote", "price",
    ]
    assert [candidate.text for candidate in result.candidates] == [
        "$19.99", "5 kg", "2024-06-18", "14:30", "“Great value”", "$19.99",
    ]
    assert [candidate.order for candidate in result.candidates] == list(range(6))
    assert [candidate.section_heading_order for candidate in result.candidates] == [
        0, 0, 0, 0, 0, 1,
    ]
    assert all(candidate.text in candidate.context for candidate in result.candidates)
    assert all(len(candidate.context) <= 240 for candidate in result.candidates)
    assert "$100" not in repr(result)
    assert "99 kg" not in repr(result)
    assert not hasattr(result, "text")
    assert not hasattr(result, "html")


def test_fact_candidates_link_to_canonical_document_spans_and_fragments():
    page = _page("page-fact-evidence", "<main><h1>Offer</h1><p>Price $19.99 today.</p></main>")
    document = build_document(page)

    result = analyze_facts(
        [page], [extract_structure(page)], documents=[document]
    )[0]

    candidate = next(item for item in result.candidates if item.kind == "price")
    assert candidate.candidate_id == "page-fact-evidence:fact:0"
    assert document.text[candidate.document_char_start:candidate.document_char_end] == "$19.99"
    assert candidate.section_id == "page-fact-evidence:section:0"
    assert candidate.fragment_id is not None
    assert candidate.zone == "main"


def test_extracts_quotes_marked_by_q_and_blockquote_elements():
    page = _page(
        "page-marked-quotes",
        "<p>He said <q>short quote</q>.</p><blockquote>A longer <b>quoted passage</b>.</blockquote>",
    )

    result = _analyze(page)[0]

    assert [(candidate.kind, candidate.text) for candidate in result.candidates] == [
        ("quote", "short quote"),
        ("quote", "A longer quoted passage."),
    ]


def test_bounds_long_quoted_candidates_and_marks_the_excerpt():
    page = _page("page-long-quote", f"<blockquote>{'quote ' * 100}</blockquote>")

    candidate = _analyze(page)[0].candidates[0]

    assert candidate.kind == "quote"
    assert len(candidate.text) == 240
    assert candidate.text_truncated is True
    assert candidate.context_truncated is True
    assert len(candidate.context) <= 240


def test_recognizes_uzbek_sums_and_keeps_phone_numbers_as_single_candidates():
    page = _page(
        "page-uzs-phone",
        "<p>Price 1 500 000 UZS or 1 500 000 so'm. Call +998 94 114 3232.</p>",
    )

    candidates = _analyze(page)[0].candidates

    assert [(item.kind, item.text) for item in candidates] == [
        ("price", "1 500 000 UZS"),
        ("price", "1 500 000 so'm"),
        ("phone", "+998 94 114 3232"),
    ]


def test_preserves_signs_on_numeric_price_and_quantity_candidates():
    page = _page(
        "page-signed-values",
        "<p>Change -12; price -$19.99; temperature -5 °C.</p>",
    )

    result = _analyze(page)[0]

    assert [(candidate.kind, candidate.text) for candidate in result.candidates] == [
        ("numeric", "-12"),
        ("price", "-$19.99"),
        ("quantity", "-5 °C"),
    ]


def test_detects_english_and_russian_month_name_dates_without_normalizing():
    page = _page(
        "page-month-dates",
        "<p>May 12, 2024; 12 мая 2024 года.</p>",
    )

    result = _analyze(page)[0]

    assert [(candidate.kind, candidate.text) for candidate in result.candidates] == [
        ("date_time", "May 12, 2024"),
        ("date_time", "12 мая 2024 года"),
    ]


def test_extracts_locale_date_spans_without_normalizing_values():
    page = _page(
        "page-french-dates",
        "<html lang='pl'><body><p>15 février 2024; 2 mars 2025. Les périodes françaises sont clairement indiquées dans ce texte.</p></body></html>",
    )
    structure = extract_structure(page)
    language = analyze_language([page], [structure])

    result = analyze_facts([page], [structure], language)[0]

    assert language[0].language_code == "fr"
    assert [(item.kind, item.text) for item in result.candidates if item.kind == "date_time"] == [
        ("date_time", "15 février 2024"),
        ("date_time", "2 mars 2025"),
    ]
    assert dict(result.operation_statuses)["locale_dates"] == "computed"
    assert all(
        item.method == "locale_dateparser"
        for item in result.candidates
        if item.kind == "date_time"
    )


def test_keeps_surface_patterns_when_locale_date_language_is_unsupported():
    page = _page("page-unknown-date-language", "<p>Offer ends 2024-06-18 with value 20.</p>")
    structure = extract_structure(page)
    language = replace(
        analyze_language([page], [structure])[0],
        language_code="xx",
        language_status="detected",
    )

    result = analyze_facts([page], [structure], [language])[0]

    assert any(item.text == "2024-06-18" for item in result.candidates)
    assert dict(result.operation_statuses)["locale_dates"] == "unsupported_language"


def test_detects_month_day_dates_when_year_is_not_stated():
    page = _page("page-yearless-dates", "<p>Offer ends May 12; возврат до 12 мая.</p>")

    result = _analyze(page)[0]

    assert [(candidate.kind, candidate.text) for candidate in result.candidates] == [
        ("date_time", "May 12"),
        ("date_time", "12 мая"),
    ]


def test_recognizes_valid_clock_times_without_accepting_invalid_meridiem_hours():
    page = _page("page-times", "<p>Open at 14:30 or 3:30 PM, not 13:30 PM.</p>")

    result = _analyze(page)[0]

    assert [candidate.text for candidate in result.candidates if candidate.kind == "date_time"] == [
        "14:30", "3:30 PM",
    ]


def test_bounds_long_page_context_and_marks_truncation():
    page = _page("page-long-context", f"<p>{'x' * 300} 42 {'y' * 300}</p>")

    result = _analyze(page)[0]
    candidate = result.candidates[0]

    assert candidate.text == "42"
    assert len(candidate.context) == 240
    assert "42" in candidate.context
    assert candidate.context_truncated is True
    assert result.analysis_status == "complete"


def test_keeps_ambiguous_date_like_numbers_and_normalizes_simple_numbers():
    page = _page("page-ambiguous", "<p>Value 03/04/2024, count 12, size 5?</p>")

    result = _analyze(page)[0]

    candidates = {candidate.text: candidate.kind for candidate in result.candidates}
    assert candidates["03/04/2024"] == "numeric"
    assert candidates["12"] == "numeric"
    assert candidates["5"] == "numeric"
    by_text = {candidate.text: candidate for candidate in result.candidates}
    assert by_text["03/04/2024"].normalized_value is None
    assert by_text["03/04/2024"].normalization_status == "ambiguous"
    assert by_text["12"].normalized_value == "12"
    assert by_text["5"].normalized_value == "5"


def test_retains_unavailable_pages_without_fabricated_candidates():
    missing = _page("page-missing", None)

    result = _analyze(missing)[0]

    assert result.analysis_status == "unavailable"
    assert result.candidates == ()
    assert result.extraction_errors


def test_leaves_source_html_unchanged_and_handles_unclosed_markup():
    html = "<body><h2>Facts<p>Published 2024-06-18"
    page = _page("page-unclosed", html)

    result = _analyze(page)[0]

    assert [(item.text, item.section_heading_order) for item in result.candidates] == [
        ("2024-06-18", 0),
    ]
    assert page.html == html
