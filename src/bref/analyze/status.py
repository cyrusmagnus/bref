"""Aggregation rules for document-level analysis status."""

from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage
from bref.analyze.structure import StructurePage


def overall_analysis_status(
    structure: StructurePage, language: LanguagePage, facts: FactsPage
) -> str:
    if structure.fetch_status != "success":
        return "failed" if structure.fetch_status == "failed" else "unavailable"
    if language.analysis_status in {"failed", "unavailable"}:
        return language.analysis_status
    fact_statuses = dict(facts.operation_statuses)
    if (
        structure.extraction_errors
        or facts.extraction_errors
        or language.analysis_status != "complete"
        or fact_statuses.get("surface_patterns") not in {None, "computed", "not_applicable"}
    ):
        return "partial"
    return "complete"
