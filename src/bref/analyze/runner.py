"""Run the completed local analysis modules over a Fetch manifest."""

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from bref.analyze.corpus import analyze_corpus
from bref.analyze.document import build_document
from bref.analyze.export import export_analysis
from bref.analyze.facts import analyze_facts
from bref.analyze.ingest import ingest_fetch_manifest, load_page_html
from bref.analyze.language import analyze_language
from bref.analyze.research import build_research_artifacts
from bref.analyze.structure import extract_structure


def run_analysis(
    manifest_path: Path,
    project_root: Path,
    output_dir: Path | None = None,
    *,
    progress: Callable[[str], None] | None = None,
    skip_cooccurrences: bool = True,
    report_mode: Literal["ai", "full"] = "ai",
) -> Path:
    """Analyze every manifest page and publish the selected report profile."""
    if report_mode not in ("ai", "full"):
        raise ValueError("report_mode must be 'ai' or 'full'.")
    pages = ingest_fetch_manifest(manifest_path, project_root, include_html=False)
    research_queries = tuple(source for page in pages for source in page.sources)
    documents = []
    structures = []
    languages = []
    facts = []
    skipped_pages = []
    for page_index, metadata in enumerate(pages, start=1):
        if progress is not None:
            progress(f"Analyze page {page_index}/{len(pages)}: starting")
        stage = "load_html"
        try:
            page = load_page_html(metadata, project_root)
            stage = "build_document"
            document = build_document(page)
            stage = "extract_structure"
            structure = extract_structure(page, document)
            stage = "analyze_language"
            language = analyze_language(
                (page,), (structure,), (document,), research_queries
            )[0]
            stage = "analyze_facts"
            fact = analyze_facts((page,), (structure,), (language,), (document,))[0]
        except Exception as error:  # noqa: BLE001 - isolate failures to this page.
            skipped_pages.append({
                "page_id": metadata.page_id,
                "url": metadata.url,
                "stage": stage,
                "error": f"{type(error).__name__}: {error}",
            })
            if progress is not None:
                progress(f"Analyze page {page_index}/{len(pages)}: skipped at {stage}")
            continue
        documents.append(document)
        structures.append(structure)
        languages.append(language)
        facts.append(fact)
        if progress is not None:
            progress(f"Analyze page {page_index}/{len(pages)}: complete")
    documents = tuple(documents)
    structures = tuple(structures)
    languages = tuple(languages)
    facts = tuple(facts)
    include_cooccurrences = not skip_cooccurrences and report_mode == "full"
    if progress is not None and report_mode == "ai" and not skip_cooccurrences:
        progress("Co-occurrences skipped in AI report mode; use full mode to include them.")
    corpus = analyze_corpus(
        structures,
        languages,
        facts,
        progress=progress,
        include_cooccurrences=include_cooccurrences,
    )
    try:
        if progress is not None:
            progress("Export: preparing research packet")
        research_artifacts = build_research_artifacts(
            structures, languages, facts, corpus, documents
        )
        full_target = output_dir if output_dir is not None else manifest_path.parent / "analysis"
        ai_target = manifest_path.parent / "ai-report"
        if report_mode == "full":
            if full_target.resolve() == ai_target.resolve():
                raise ValueError("Full analysis output cannot use the AI report directory.")
            if progress is not None:
                progress("Export: writing full analysis artifacts")
            result = export_analysis(
                full_target,
                structures,
                languages,
                facts,
                corpus,
                documents,
                source_manifest_name=manifest_path.name,
                skipped_pages=skipped_pages,
                report_mode="full",
                research_artifacts=research_artifacts,
            )
            if progress is not None:
                progress("Export: writing AI-ready packet")
            export_analysis(
                ai_target,
                structures,
                languages,
                facts,
                corpus,
                documents,
                source_manifest_name=manifest_path.name,
                skipped_pages=skipped_pages,
                report_mode="ai",
                research_artifacts=research_artifacts,
            )
        else:
            ai_target = output_dir if output_dir is not None else ai_target
            if progress is not None:
                progress("Export: writing AI-ready packet")
            result = export_analysis(
                ai_target,
                structures,
                languages,
                facts,
                corpus,
                documents,
                source_manifest_name=manifest_path.name,
                skipped_pages=skipped_pages,
                report_mode="ai",
                research_artifacts=research_artifacts,
            )
        if progress is not None:
            progress("Analyze complete")
        return result
    finally:
        corpus.close()
