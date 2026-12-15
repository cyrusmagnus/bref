import json

from bref.analyze.corpus import TermStatistics, analyze_corpus
from bref.analyze.document import build_document
from bref.analyze.export import export_analysis
from bref.analyze.facts import analyze_facts
from bref.analyze.ingest import IngestedPage
from bref.analyze.language import analyze_language, find_kwic
from bref.analyze.research import _keyphrase_artifacts, _top_by_language, _top_n
from bref.analyze.structure import extract_structure


def test_bounded_research_previews_match_full_sort_and_grouping():
    rows = [
        TermStatistics(
            language="en" if index % 2 else "ru",
            term=f"term-{index:03}",
            collection_frequency=index % 13,
            document_frequency=index % 7,
            idf=1.0,
            page_frequencies=(),
            tf_idf=(),
            representation="lemma" if index % 3 else "surface",
        )
        for index in range(137)
    ]
    key = lambda item: (
        -item.collection_frequency,
        -item.document_frequency,
        item.language,
        item.representation,
        item.term,
    )
    full_sorted = sorted(rows, key=key)

    assert _top_n(iter(rows), 7, key) == full_sorted[:7]
    actual = _top_by_language(
        iter(rows), 7, "corpus.json:term_statistics", [], key, lambda item: item.term
    )
    expected = {}
    for language in sorted({item.language for item in rows}):
        group = [item for item in full_sorted if item.language == language]
        expected[language] = {
            "sort_method": [],
            "total_count": len(group),
            "shown_count": min(len(group), 7),
            "full_data_reference": "corpus.json:term_statistics",
            "language": language,
            "corpus_id": None,
            "aggregation_scope": "language_group",
            "content_scope": "all_extracted_content",
            "items": [item.term for item in group[:7]],
        }
    assert actual == expected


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


def test_analyze_exports_structural_markdown_and_resolvable_geo_evidence(tmp_path, monkeypatch):
    import bref.analyze.language as language_module

    monkeypatch.setattr(language_module, "_identify_language", lambda _text, _declared: ("en", "detected", "test", 1.0))
    page = _page("en", "")
    html = '''<html lang="en"><body><main><h1>Research</h1><h2>How does it work?</h2>
    <p>It works with <a href="https://source.example.org/guide">an external source</a>.</p>
    <dl><dt>Automation</dt><dd>A process handled by software.</dd></dl>
    <blockquote>A quoted statement.</blockquote><p>Costs 250 AED.</p>
    <table><tr><th>Plan</th><th>Price</th></tr><tr><td>Basic</td><td>250 AED</td></tr></table>
    <ol><li>Install<ul><li>Configure</li></ul></li><li>Launch</li></ol>
    <details><summary>More details</summary><p>Additional description.</p></details>
    <script type="application/ld+json">{"@context":"https://schema.org","@type":"FAQPage","mainEntity":[{"@type":"Question","name":"How?"}]}</script>
    </main></body></html>'''
    page = IngestedPage(**{**page.__dict__, "html": html})
    document = build_document(page)
    structure = extract_structure(page, document)
    language = analyze_language([page], [structure], [document])[0]
    facts = analyze_facts([page], [structure], [language], [document])
    corpus = analyze_corpus([structure], [language], facts)
    output = tmp_path / "analysis"

    export_analysis(output, [structure], [language], facts, corpus, [document])

    geo = [json.loads(line) for line in (output / "research/evidence/geo-aeo.jsonl").read_text(encoding="utf-8").splitlines()]
    kinds = {item["observation_type"] for item in geo}
    assert {"question_heading", "section_first_paragraph", "section_first_sentence", "definition_term", "definition_description", "quote", "numeric_candidate", "table", "ordered_list", "unordered_list", "details_summary", "faq_schema"} <= kinds
    for item in geo:
        if "document_char_start" in item:
            assert document.text[item["document_char_start"]:item["document_char_end"]] == item["raw_value"]
    markdown = next((output / "research/structured_pages").glob("*.md")).read_text(encoding="utf-8")
    assert "1. Install" in markdown and "  - Configure" in markdown
    assert "| Plan | Price |" in markdown
    assert "[an external source](https://source.example.org/guide)" in markdown
    assert "> A quoted statement." in markdown
    assert "serp_provenance:" in markdown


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
