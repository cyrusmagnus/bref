"""Run the completed local analysis modules over a Fetch manifest."""

from pathlib import Path

from bref.analyze.corpus import analyze_corpus
from bref.analyze.document import build_document
from bref.analyze.export import export_analysis
from bref.analyze.facts import analyze_facts
from bref.analyze.ingest import ingest_fetch_manifest, load_page_html
from bref.analyze.language import analyze_language
from bref.analyze.structure import extract_structure


def run_analysis(
    manifest_path: Path, project_root: Path, output_dir: Path | None = None
) -> Path:
    """Analyze every manifest page and return the published artifact manifest."""
    pages = ingest_fetch_manifest(manifest_path, project_root, include_html=False)
    research_queries = tuple(source for page in pages for source in page.sources)
    documents = []
    structures = []
    languages = []
    facts = []
    for metadata in pages:
        page = load_page_html(metadata, project_root)
        document = build_document(page)
        structure = extract_structure(page, document)
        language = analyze_language(
            (page,), (structure,), (document,), research_queries
        )[0]
        fact = analyze_facts((page,), (structure,), (language,), (document,))[0]
        documents.append(document)
        structures.append(structure)
        languages.append(language)
        facts.append(fact)
    documents = tuple(documents)
    structures = tuple(structures)
    languages = tuple(languages)
    facts = tuple(facts)
    corpus = analyze_corpus(structures, languages, facts)
    target = output_dir if output_dir is not None else manifest_path.parent / "analysis"
    try:
        return export_analysis(
            target,
            structures,
            languages,
            facts,
            corpus,
            documents,
            source_manifest_name=manifest_path.name,
        )
    finally:
        corpus.close()
