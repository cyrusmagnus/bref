"""Run the completed local analysis modules over a Fetch manifest."""

from pathlib import Path

from bref.analyze.corpus import analyze_corpus
from bref.analyze.export import export_analysis
from bref.analyze.facts import analyze_facts
from bref.analyze.ingest import ingest_fetch_manifest
from bref.analyze.language import analyze_language
from bref.analyze.structure import extract_structure


def run_analysis(
    manifest_path: Path, project_root: Path, output_dir: Path | None = None
) -> Path:
    """Analyze every manifest page and return the published artifact manifest."""
    pages = ingest_fetch_manifest(manifest_path, project_root)
    structures = tuple(extract_structure(page) for page in pages)
    languages = analyze_language(pages, structures)
    facts = analyze_facts(pages, structures, languages)
    corpus = analyze_corpus(structures, languages, facts)
    target = output_dir if output_dir is not None else manifest_path.parent / "analysis"
    return export_analysis(target, structures, languages, facts, corpus)
