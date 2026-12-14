from bref.analyze.document import build_document
from bref.analyze.ingest import IngestedPage
from bref.analyze.overlap import exact_fragment_overlaps
from bref.analyze.text import extract_text
from bref.fetch.input import SerpSource


def test_separates_adjacent_links_and_buttons_but_preserves_inline_words():
    extracted = extract_text(
        "<nav><a>Модули</a><a>Решения</a><button>Демо</button><button>Разбор</button></nav>"
        "<p>hel<strong>lo</strong> <span>world</span></p>"
    )

    assert extracted.text == "Модули Решения Демо Разбор hello world"


def test_preserves_structural_boundaries_and_multilingual_text():
    extracted = extract_text(
        "<h1>Заголовок</h1><p>中文日本語 한국어 ไทย العربية</p>"
        "<ul><li>Первый</li><li>Второй</li></ul>"
        "<table><tr><td>цена</td><td>10 UZS</td></tr></table>"
    )

    assert extracted.text == "Заголовок 中文日本語 한국어 ไทย العربية Первый Второй цена 10 UZS"
    assert dict(extracted.paragraph_counts) == {0: 1}
    assert extracted.ranges


def test_extracts_content_fragments_with_offsets_and_section_links():
    extracted = extract_text("<h1>Раздел</h1><p>Первый <strong>абзац</strong>.</p><ul><li>Пункт</li></ul>")

    fragments = [(item.kind, item.text, extracted.text[item.char_start:item.char_end]) for item in extracted.fragments]
    assert fragments == [
        ("heading", "Раздел", "Раздел"),
        ("paragraph", "Первый абзац.", "Первый абзац."),
        ("list_item", "Пункт", "Пункт"),
    ]
    assert [item.section_order for item in extracted.fragments] == [0, 0, 0]
    assert [(item.heading, item.level) for item in extracted.sections] == [("Раздел", 1)]


def test_fragment_coverage_includes_generic_containers_and_controls():
    extracted = extract_text(
        "<div>Характеристика <span>значение</span></div>"
        "<button>Демо</button><a href='/details'>Подробнее</a>"
    )

    covered = {
        position
        for fragment in extracted.fragments
        for position in range(fragment.char_start, fragment.char_end)
    }
    assert all(
        character.isspace() or position in covered
        for position, character in enumerate(extracted.text)
    )
    assert [(fragment.kind, fragment.text) for fragment in extracted.fragments] == [
        ("generic_text", "Характеристика значение"),
        ("button_text", "Демо"),
        ("link_text", "Подробнее"),
    ]


def test_generic_fragments_keep_sibling_block_boundaries():
    extracted = extract_text("<div>red</div><div>fox</div>")

    assert [fragment.text for fragment in extracted.fragments] == ["red", "fox"]
    assert [fragment.kind for fragment in extracted.fragments] == ["generic_text", "generic_text"]


def test_atomic_fragments_cover_nested_content_without_double_counting():
    page = IngestedPage(
        "nested-atoms", "https://example.test/", None, "page.html",
        "<main><p>Before <a>click</a> after</p><ul><li>outer<ul><li>inner</li></ul></li></ul></main>",
        (), "success", 1, None, None,
    )

    document = build_document(page)
    atomic = [fragment for fragment in document.fragments if fragment.is_atomic]
    coverage = [0] * len(document.text)
    for fragment in atomic:
        for position in range(fragment.char_start, fragment.char_end):
            if not document.text[position].isspace():
                coverage[position] += 1

    assert all(count == 1 for count, character in zip(coverage, document.text, strict=True) if not character.isspace())
    assert document.coverage.uncovered_character_count == 0
    assert any(fragment.child_fragment_ids for fragment in document.fragments if not fragment.is_atomic)


def test_document_reports_fragment_coverage():
    page = IngestedPage(
        "coverage", "https://example.test/", None, "page.html",
        "<main><div>Text <span>inside</span></div></main>", (), "success", 1, None, None,
    )

    document = build_document(page)

    assert document.coverage.canonical_character_count == len(document.text)
    assert document.coverage.content_character_count == len(document.text.replace(" ", ""))
    assert document.coverage.fragment_covered_character_count == document.coverage.content_character_count
    assert document.coverage.uncovered_character_count == 0
    assert document.coverage.coverage_ratio == 1.0
    assert document.coverage.uncovered_reasons == ()


def test_line_break_creates_a_text_and_lexical_boundary():
    extracted = extract_text("<p>First line<br>Second line</p>")

    assert extracted.text == "First line\nSecond line"


def test_document_models_unheaded_content_as_a_resolvable_section():
    page = IngestedPage(
        "page-prelude", "https://example.test/", None, "page.html",
        "<p>Text before headings</p>", (), "success", 1, None, None,
    )

    document = build_document(page)

    assert len(document.sections) == 1
    section = document.sections[0]
    assert section.section_id == "page-prelude:section:unheaded"
    assert section.order is None
    assert document.text[section.char_start:section.char_end] == "Text before headings"
    assert section.fragment_ids == ("page-prelude:fragment:0",)
    assert document.fragments[0].section_id == section.section_id


def test_groups_exact_normalized_fragment_duplicates_across_pages():
    first = IngestedPage(
        "page-a", "https://a.example/", None, "a.html",
        "<p>Same   paragraph</p>", (), "success", 1, None, None,
    )
    second = IngestedPage(
        "page-b", "https://b.example/", None, "b.html",
        "<p>same paragraph</p>", (), "success", 1, None, None,
    )

    overlaps = exact_fragment_overlaps((build_document(first), build_document(second)))

    assert len(overlaps) == 1
    assert overlaps[0].normalization == "whitespace_casefold"
    assert overlaps[0].page_ids == ("page-a", "page-b")
    assert len(overlaps[0].fragment_ids) == 2


def test_builds_stable_page_scoped_document_ids_and_content_zones():
    page = IngestedPage(
        page_id="page-id",
        url="https://example.test/",
        final_url=None,
        html_path="page.html",
        html="<nav><p>Menu</p></nav><main><h1>Title</h1><p>Body</p></main>",
        sources=(SerpSource("cluster", "query", "us", "en", 1, 1),),
        fetch_status="success",
        fetch_attempts=1,
        fetch_error=None,
        ingest_error=None,
    )

    document = build_document(page)
    again = build_document(page)

    assert document.text == "Menu Title Body"
    assert [fragment.fragment_id for fragment in document.fragments] == [
        fragment.fragment_id for fragment in again.fragments
    ]
    assert [item.zone for item in document.fragments] == ["navigation", "main", "main"]
    assert document.fragments[1].section_id == "page-id:section:0"
    prelude, section = document.sections
    assert prelude.order is None
    assert prelude.fragment_ids == ("page-id:fragment:0",)
    assert section.fragment_ids == ("page-id:fragment:1", "page-id:fragment:2")
    assert document.text[section.char_start:section.char_end] == "Title Body"
