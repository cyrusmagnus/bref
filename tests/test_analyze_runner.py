import json

from bref.analyze import runner
from bref.analyze.runner import run_analysis


def test_runs_local_analysis_pipeline_and_exports_all_available_evidence(tmp_path):
    report_dir = tmp_path / "reports" / "sample"
    report_dir.mkdir(parents=True)
    html_path = tmp_path / "data" / "html" / "page.html"
    html_path.parent.mkdir(parents=True)
    html = (
        "<html lang='pl'><head><title>Promocja</title><meta name='author' content='A. Writer'>"
        '<script type="application/ld+json">{"@type":"FAQPage"}</script>'
        "</head><body><h1>Casino bonus</h1><p>Cena 20 zł.</p></body></html>"
    )
    html_path.write_text(html, encoding="utf-8")
    manifest_path = report_dir / "fetch.json"
    manifest = {
        "input": "serp.json",
        "pages": [{
            "url": "https://example.com/",
            "final_url": "https://example.com/",
            "html_path": "data/html/page.html",
            "sources": [{
                "cluster_id": "cluster-a", "query": "casino bonus", "geo": "pl",
                "language": "pl", "serp_page": 1, "serp_rank": 1,
            }],
            "status": "success", "attempts": 1, "error": None,
        }],
        "summary": {"total": 1},
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    manifest_before = manifest_path.read_bytes()
    html_before = html_path.read_bytes()

    progress = []
    manifest_out = run_analysis(
        manifest_path,
        tmp_path,
        progress=progress.append,
        skip_cooccurrences=False,
        report_mode="full",
    )

    assert progress[0] == "Analyze page 1/1: starting"
    assert "Analyze page 1/1: complete" in progress
    assert "Corpus stage 7/7: co-occurrences across 1 pages" in progress
    assert "Corpus co-occurrences: page 1/1" in progress
    assert progress[-1] == "Analyze complete"
    output = report_dir / "analysis"
    assert manifest_out == output / "analysis.json"
    ai_report = report_dir / "ai-report"
    assert (ai_report / "analysis.json").exists()
    assert (ai_report / "README.md").exists()
    analysis_manifest = json.loads(manifest_out.read_text(encoding="utf-8"))
    assert analysis_manifest["source_manifest"] == "fetch.json"
    assert analysis_manifest["page_count"] == 1
    assert analysis_manifest["artifact_hash_algorithm"] == "sha256"
    assert {path.name for path in output.iterdir()} == {
        "analysis.json", "pages.jsonl", "structure.jsonl", "sections.jsonl",
        "fragments.jsonl", "language.jsonl", "facts.jsonl", "corpus.json", "statistics", "research",
        ".generations",
    }
    pages = [json.loads(line) for line in (output / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    language = json.loads((output / "language.jsonl").read_text(encoding="utf-8").splitlines()[0])
    sections = [json.loads(line) for line in (output / "sections.jsonl").read_text(encoding="utf-8").splitlines()]
    fragments = [json.loads(line) for line in (output / "fragments.jsonl").read_text(encoding="utf-8").splitlines()]
    research_summary = json.loads((output / "research" / "summary.json").read_text(encoding="utf-8"))
    overview = (output / "research" / "overview.md").read_text(encoding="utf-8")
    corpus = json.loads((output / "corpus.json").read_text(encoding="utf-8"))
    assert pages[0]["title"] == "Promocja"
    assert pages[0]["full_text"] == "Casino bonus Cena 20 z\u0142."
    assert sections[0]["heading"] == "Casino bonus"
    assert [fragment["kind"] for fragment in fragments] == ["heading", "paragraph"]
    assert research_summary["page_count"] == 1
    assert "casino bonus" in overview
    markdown_path = next((output / "research" / "pages").glob("*.md"))
    page_markdown = markdown_path.read_text(encoding="utf-8")
    assert "visible_text_characters:" in page_markdown
    assert "Casino bonus Cena 20 z\u0142." in page_markdown
    commercial = [
        json.loads(line)
        for line in (output / "research" / "evidence" / "commercial.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    authorship = [
        json.loads(line)
        for line in (output / "research" / "evidence" / "authorship.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    geo_aeo = [
        json.loads(line)
        for line in (output / "research" / "evidence" / "geo-aeo.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert any(item["raw_value"] == "20" and item["kind"] == "numeric" for item in commercial)
    assert any(item["raw_value"] == "A. Writer" for item in authorship)
    assert any("FAQPage" in item.get("types", ()) for item in geo_aeo)
    assert pages[0]["language_status"] == "declared"
    assert language["query_matches"][0]["occurrence_count"] == 1
    assert dict(corpus["operation_statuses"])["lexical_statistics"] == "computed"
    assert corpus["term_statistics"]
    assert corpus["query_relevance"]
    assert manifest_path.read_bytes() == manifest_before
    assert html_path.read_bytes() == html_before

def test_uses_explicit_output_directory(tmp_path):
    report_dir = tmp_path / "reports" / "sample"
    report_dir.mkdir(parents=True)
    html_dir = tmp_path / "data" / "html"
    html_dir.mkdir(parents=True)
    (html_dir / "page.html").write_text("<html><body>Text</body></html>", encoding="utf-8")
    manifest_path = report_dir / "fetch.json"
    manifest_path.write_text(json.dumps({
        "input": "serp.json", "summary": {"total": 1},
        "pages": [{
            "url": "https://example.com/", "final_url": None,
            "html_path": "data/html/page.html", "sources": [],
            "status": "success", "attempts": 1, "error": None,
        }],
    }), encoding="utf-8")
    output = tmp_path / "custom-analysis"

    result = run_analysis(manifest_path, tmp_path, output)

    assert result == output / "analysis.json"


def test_skips_page_exceptions_and_cooccurrences(tmp_path, monkeypatch):
    report_dir = tmp_path / "reports" / "sample"
    report_dir.mkdir(parents=True)
    html_dir = tmp_path / "data" / "html"
    html_dir.mkdir(parents=True)
    (html_dir / "bad.html").write_text("<html><body>Bad</body></html>", encoding="utf-8")
    (html_dir / "good.html").write_text("<html><body>Good text</body></html>", encoding="utf-8")
    manifest_path = report_dir / "fetch.json"
    manifest_path.write_text(json.dumps({
        "input": "serp.json", "summary": {"total": 2},
        "pages": [
            {"url": "https://example.com/bad", "final_url": None,
             "html_path": "data/html/bad.html", "sources": [],
             "status": "success", "attempts": 1, "error": None},
            {"url": "https://example.com/good", "final_url": None,
             "html_path": "data/html/good.html", "sources": [],
             "status": "success", "attempts": 1, "error": None},
        ],
    }), encoding="utf-8")
    build_document = runner.build_document

    def fail_one_page(page):
        if page.url.endswith("/bad"):
            raise KeyError(1)
        return build_document(page)

    monkeypatch.setattr(runner, "build_document", fail_one_page)
    output = run_analysis(manifest_path, tmp_path, skip_cooccurrences=True)

    analysis = json.loads(output.read_text(encoding="utf-8"))
    pages = [json.loads(line) for line in (output.parent / "pages.jsonl").read_text(encoding="utf-8").splitlines()]
    corpus = json.loads((output.parent / "corpus.json").read_text(encoding="utf-8"))
    assert analysis["page_count"] == 1
    skipped = analysis["skipped_pages"][0]
    assert skipped["page_id"]
    assert skipped["url"] == "https://example.com/bad"
    assert skipped["stage"] == "build_document"
    assert skipped["error"] == "KeyError: 1"
    assert pages[0]["url"] == "https://example.com/good"
    assert dict(corpus["operation_statuses"])["cooccurrences"] == "skipped"
