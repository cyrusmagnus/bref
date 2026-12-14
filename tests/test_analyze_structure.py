from dataclasses import replace

import pytest

from bref.analyze.document import build_document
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


def test_models_table_cells_headers_spans_and_canonical_references():
    page = _page(
        html=(
            "<h2>Plans</h2><table><caption>Plans</caption><tr>"
            '<th scope="col">Name</th><th scope="col">Price</th></tr>'
            '<tr><td rowspan="2">Basic</td><td>10</td></tr>'
            "<tr><td>20</td></tr></table>"
        )
    )
    document = build_document(page)

    result = extract_structure(page, document)

    table = result.tables[0]
    assert table.row_count == 3
    assert table.column_count == 2
    assert table.caption == "Plans"
    assert table.section_id == document.sections[0].section_id
    assert table.rows[1][0].row_span == 2
    assert table.rows[1][0].fragment_id is not None
    assert next(fragment for fragment in document.fragments if fragment.fragment_id == table.rows[1][0].fragment_id).dom_tag == "td"
    assert table.rows[1][1].header_ids == (table.rows[0][1].cell_id,)
    assert table.fragment_ids


def test_models_nested_lists_without_duplicate_item_text():
    page = _page(
        html="<ul><li>Outer<ul><li>Inner</li></ul> end</li><li>Next</li></ul>"
    )
    document = build_document(page)

    result = extract_structure(page, document)

    parent, child = result.lists
    assert parent.kind == "unordered"
    assert child.parent_list_id == parent.list_id
    assert child.parent_item_id == parent.items[0].item_id
    assert [item.text for item in parent.items] == ["Outer end", "Next"]
    assert [item.text for item in child.items] == ["Inner"]
    assert all(item.fragment_id for listing in result.lists for item in listing.items)
    outer_fragment = next(
        fragment for fragment in document.fragments
        if fragment.fragment_id == parent.items[0].fragment_id
    )
    assert "Inner" in outer_fragment.text
    assert "Inner" not in parent.items[0].text


def test_finishes_unclosed_table_and_list_markup():
    page = _page(html="<table><tr><td>Cell<ul><li>Item")

    result = extract_structure(page, build_document(page))

    assert result.tables[0].rows[0][0].text == "CellItem"
    assert result.lists[0].items[0].text == "Item"


def test_ignores_noscript_and_template_subtrees_for_visible_structure():
    page = _page(
        html=(
            '<noscript><a href="/hidden">Hidden</a><img src="/hidden.png"></noscript>'
            '<template><a href="/template">Template</a></template>'
            '<a href="/visible">Visible</a>'
        )
    )

    result = extract_structure(page, build_document(page))

    assert [link.href for link in result.links] == ["/visible"]
    assert [media.tag for media in result.media] == []
    assert result.links[0].fragment_id is not None


def test_preserves_source_separated_metadata_and_offline_link_provenance():
    page = _page(
        html=(
            '<html lang="en"><head><meta name="description" content="Standard">'
            '<meta property="og:description" content="Social">'
            '<link rel="canonical" href="/canonical">'
            '<link rel="preload" href="/assets/site.css" as="style"></head><body>'
            '<main><a href="/inside" rel="nofollow">Inside</a>'
            '<a href="https://outside.com/path">Outside</a></main></body></html>'
        )
    )
    document = build_document(page)

    result = extract_structure(page, document)

    descriptions = [item.value for item in result.metadata if item.name == "description"]
    assert descriptions == ["Standard"]
    assert [item.name for item in result.metadata if "description" in item.name] == ["description", "og:description"]
    canonical = next(item for item in result.metadata if item.name == "canonical")
    assert canonical.value == "/canonical"
    assert canonical.resolved_value == "https://example.com/canonical"
    preload = next(item for item in result.metadata if item.name == "preload")
    assert preload.resolved_value == "https://example.com/assets/site.css"
    inside, outside = result.links
    assert inside.link_type == "internal"
    assert inside.resolved_url == "https://example.com/inside"
    assert inside.registered_domain == "example.com"
    assert inside.rel == ("nofollow",)
    assert inside.fragment_id is not None
    assert outside.link_type == "external"
    assert outside.registered_domain == "outside.com"


def test_preserves_jsonld_arrays_graphs_nested_values_and_parse_errors():
    page = _page(
        html=(
            '<script type="application/ld+json">'
            '[{"@type":"Article","author":{"@type":"Person","name":"A"}},'
            '{"@graph":[{"@type":"Organization","name":"B"}]}]'
            '</script><script type="application/ld+json">{broken</script>'
        )
    )

    result = extract_structure(page, build_document(page))

    assert result.structured_data[0].format == "json-ld"
    assert result.structured_data[0].data[0]["author"]["name"] == "A"
    assert result.structured_data[0].data[1]["@graph"][0]["@type"] == "Organization"
    assert result.extraction_errors == ("invalid_json_ld",)


def test_extracts_media_attributes_without_fetching_assets():
    page = _page(
        html=(
            '<main><figure><img src="/image.webp" srcset="/small.webp 1x" '
            'alt="Product" width="640" loading="lazy">'
            "<figcaption>Product caption</figcaption></figure></main>"
        )
    )

    result = extract_structure(page, build_document(page))

    image = next(item for item in result.media if item.tag == "img")
    figure = next(item for item in result.media if item.tag == "figure")
    assert dict(image.attributes)["alt"] == "Product"
    assert dict(image.attributes)["srcset"] == "/small.webp 1x"
    assert image.resolved_source == "https://example.com/image.webp"
    assert image.zone == "main"
    assert figure.caption == "Product caption"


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
    assert root.section_id == "page_abc:section:0"
    assert root.char_start is not None
    assert [(heading.level, heading.text) for heading in root.children] == [
        (3, "Deep first"),
        (2, "Next section"),
    ]
    assert [(heading.level, heading.text) for heading in root.children[1].children] == [
        (3, "Child"),
    ]


def test_link_anchor_text_comes_from_the_canonical_document():
    page = _page(html="<html><body><a href='/item'>HTML text</a></body></html>")
    document = build_document(page)
    anchor = next(fragment for fragment in document.fragments if fragment.dom_tag == "a")
    document = replace(
        document,
        fragments=tuple(
            replace(fragment, text="canonical anchor") if fragment is anchor else fragment
            for fragment in document.fragments
        ),
    )

    result = extract_structure(page, document)

    assert result.links[0].text == "canonical anchor"


def test_structure_headings_reference_canonical_sections():
    page = _page(html="<html><body><h1>Title</h1><h2>Section</h2></body></html>")
    document = build_document(page)

    result = extract_structure(page, document)

    assert result.headings[0].section_id == "page_abc:section:0"
    assert result.headings[0].char_start == document.sections[0].char_start
    assert result.headings[0].children[0].section_id == "page_abc:section:1"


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

    assert [control.control_id for control in result.controls] == [
        f"{page.page_id}:control:{index}" for index in range(6)
    ]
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
