import pytest

from bref.analyze.ingest import IngestedPage
from bref.analyze.structure import extract_structure
from bref.fetch.input import SerpSource


def _page(*, html, status="success", ingest_error=None, attempts=1, fetch_error=None):
    return IngestedPage(
        page_id="page_abc",
        url="https://example.com/",
        final_url="https://example.com/",
        html_path="data/html/example.html",
        html=html,
        sources=(SerpSource("cluster-a", "example query", "pl", "pl", 1, 4),),
        fetch_status=status,
        fetch_attempts=attempts,
        fetch_error=fetch_error,
        ingest_error=ingest_error,
    )


def test_extracts_metadata_and_ordered_heading_tree():
    page = _page(
        html=(
            '<html lang="pl"><head><title>  Example\n Site </title>'
            '<meta name="description" content=" Page description "></head><body>'
            "<h1>Overview</h1><h3>Deep first</h3><h2>Next section</h2>"
            "<h3>Child</h3></body></html>"
        )
    )

    result = extract_structure(page)

    assert result.page_id == page.page_id
    assert result.url == page.url
    assert result.final_url == page.final_url
    assert result.sources == page.sources
    assert result.fetch_status == page.fetch_status
    assert result.ingest_error is None
    assert result.title == "Example Site"
    assert result.meta_description == "Page description"
    assert result.declared_language == "pl"
    assert [heading.text for heading in result.headings] == ["Overview"]
    root = result.headings[0]
    assert [(heading.level, heading.text) for heading in root.children] == [
        (3, "Deep first"),
        (2, "Next section"),
    ]
    assert [(heading.level, heading.text) for heading in root.children[1].children] == [
        (3, "Child"),
    ]


def test_uses_first_nonempty_title_when_multiple_are_present():
    page = _page(html="<title>First title</title><title>Later title</title>")

    result = extract_structure(page)

    assert result.title == "First title"


def test_separates_adjacent_inline_elements_in_heading_text():
    page = _page(html='<h1><a href="/modules">Модули</a><a href="/solutions">Решения</a></h1>')

    result = extract_structure(page)

    assert result.headings[0].text == "Модули Решения"
    assert [link.text for link in result.links] == ["Модули", "Решения"]


def test_extracts_links_in_source_order_without_resolving_destinations():
    page = _page(
        html=(
            '<a href="/first?x=1&amp;y=2"> First <strong>link</strong> </a>'
            '<a href="https://outside.example/path">Second</a>'
        )
    )

    result = extract_structure(page)

    assert [(link.href, link.text) for link in result.links] == [
        ("/first?x=1&y=2", "First link"),
        ("https://outside.example/path", "Second"),
    ]


def test_script_and_style_data_are_not_treated_as_visible_text():
    page = _page(
        html=(
            '<h1>Title<script>ignore heading noise</script></h1>'
            '<a href="/target">Visible<style>.hidden { display:none }</style> link</a>'
        )
    )

    result = extract_structure(page)

    assert result.headings[0].text == "Title"
    assert result.links[0].text == "Visible link"


def test_extracts_controls_and_resolves_available_label_evidence():
    page = _page(
        html=(
            '<form aria-label="Search form">'
            '<label for="query">Search query</label>'
            '<input id="query" name="q" type="search" aria-label="Find games">'
            '<label><input name="offers" type="checkbox">Weekly offers</label>'
            '<button aria-labelledby="submit-label">Go</button>'
            '<span id="submit-label">Submit search</span>'
            '<select name="country"></select><textarea></textarea>'
            '</form>'
        )
    )

    result = extract_structure(page)

    assert [control.tag for control in result.controls] == [
        "form", "input", "input", "button", "select", "textarea"
    ]
    assert [control.labels for control in result.controls] == [
        ("Search form",),
        ("Find games", "Search query"),
        ("Weekly offers",),
        ("Submit search", "Go"),
        (),
        (),
    ]
    assert dict(result.controls[1].attributes)["aria-label"] == "Find games"
    assert dict(result.controls[4].attributes)["name"] == "country"
    assert result.controls[5].attributes == ()


def test_extracts_structured_data_and_isolates_malformed_jsonld():
    page = _page(
        html=(
            '<script type="application/ld+json">{"@type":"Article","name":"Example","keywords":["casino"]}</script>'
            '<div itemscope itemtype="https://schema.org/Article">'
            '<h1 itemprop="headline">A headline</h1></div>'
            '<span typeof="Thing" property="name" content="A value"></span>'
            '<script type="application/ld+json">{bad json}</script>'
        )
    )

    result = extract_structure(page)

    assert [item.format for item in result.structured_data] == [
        "json-ld",
        "microdata",
        "microdata",
        "rdfa",
    ]
    assert result.structured_data[0].data == {
        "@type": "Article",
        "name": "Example",
        "keywords": ("casino",),
    }
    assert result.structured_data[0].order < result.structured_data[1].order
    assert result.structured_data[2].data["value"] == "A headline"
    assert result.structured_data[3].data["value"] == "A value"
    with pytest.raises(TypeError):
        result.structured_data[0].data["name"] = "mutated"
    with pytest.raises(TypeError):
        result.structured_data[0].data["keywords"][0] = "mutated"
    with pytest.raises(TypeError):
        result.structured_data[2].data["value"] = "mutated"
    assert result.extraction_errors == ("invalid_json_ld",)


def test_preload_link_is_not_misclassified_as_rdfa():
    page = _page(html='<link rel="preload" href="/font.woff2">')

    result = extract_structure(page)

    assert result.structured_data == ()


def test_deeply_nested_jsonld_is_a_page_local_error():
    nested = "[" * 1200 + "0" + "]" * 1200
    page = _page(html=f'<script type="application/ld+json">{nested}</script>')

    result = extract_structure(page)

    assert result.structured_data == ()
    assert result.extraction_errors == ("invalid_json_ld",)


def test_records_block_kinds_in_document_order_and_by_section():
    page = _page(
        html=(
            "<p>Intro text</p><h1>Section</h1><p>Body not copied</p>"
            "<ol><li>One</li></ol><table></table><blockquote>Quote</blockquote>"
            "<figure><img src='/image.jpg'></figure><video></video>"
            "<audio></audio><iframe src='/embed'></iframe>"
        )
    )

    result = extract_structure(page)

    assert [(block.kind, block.order, block.section_heading_order) for block in result.blocks] == [
        ("paragraph", 0, None),
        ("paragraph", 1, 0),
        ("ordered-list", 2, 0),
        ("table", 3, 0),
        ("blockquote", 4, 0),
        ("figure", 5, 0),
        ("image", 6, 0),
        ("video", 7, 0),
        ("audio", 8, 0),
        ("iframe", 9, 0),
    ]
    assert result.block_counts == (
        ("paragraph", 2),
        ("ordered-list", 1),
        ("table", 1),
        ("blockquote", 1),
        ("figure", 1),
        ("image", 1),
        ("video", 1),
        ("audio", 1),
        ("iframe", 1),
    )


def test_empty_and_unclosed_html_are_processed_without_dropping_the_page():
    empty = extract_structure(_page(html=""))
    unclosed = extract_structure(_page(html="<html><body><h2>Open heading"))

    assert empty.title is None
    assert empty.headings == ()
    assert [(heading.level, heading.text) for heading in unclosed.headings] == [(2, "Open heading")]
    assert unclosed.extraction_errors == ()


def test_failed_page_never_parses_stale_html():
    page = _page(html="<h1>Stale content</h1>", status="failed")

    result = extract_structure(page)

    assert result.fetch_status == "failed"
    assert result.headings == ()
    assert result.links == ()


def test_failed_page_is_retained_without_html_extraction():
    page = _page(
        html=None,
        status="failed",
        ingest_error="FileNotFoundError",
        attempts=5,
        fetch_error="TimeoutException",
    )

    result = extract_structure(page)

    assert result.page_id == page.page_id
    assert result.fetch_status == "failed"
    assert result.fetch_attempts == 5
    assert result.fetch_error == "TimeoutException"
    assert result.ingest_error == "FileNotFoundError"
    assert result.title is None
    assert result.headings == ()
    assert result.links == ()
    assert result.structured_data == ()
    assert result.controls == ()
    assert result.extraction_errors == ()
