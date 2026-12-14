"""Deterministic, compact research entry points for external analysis."""

from urllib.parse import urlsplit

from bref.analyze.corpus import CorpusAnalysis
from bref.analyze.document import CanonicalDocument
from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage
from bref.analyze.status import overall_analysis_status
from bref.analyze.structure import StructurePage

SUMMARY_LIMIT = 50


def build_research_artifacts(
    structures: tuple[StructurePage, ...],
    languages: tuple[LanguagePage, ...],
    facts: tuple[FactsPage, ...],
    corpus: CorpusAnalysis,
    documents: tuple[CanonicalDocument, ...],
) -> dict[str, object]:
    languages_by_id = {page.page_id: page for page in languages}
    facts_by_id = {page.page_id: page for page in facts}
    documents_by_id = {document.page_id: document for document in documents}
    successful = sum(page.fetch_status == "success" for page in structures)
    terms = sorted(
        corpus.term_statistics,
        key=lambda item: (-item.collection_frequency, -item.document_frequency, item.language, item.term),
    )
    ngrams = sorted(
        corpus.ngram_statistics,
        key=lambda item: (-item.occurrence_count, -item.document_frequency, item.language, item.n, item.term),
    )
    domains = sorted({urlsplit(page.url).hostname for page in structures if urlsplit(page.url).hostname})
    query_rows = [
        {
            "cluster_id": item.cluster_id,
            "query": item.query,
            "geo": item.geo,
            "language": item.language,
            "source_page_count": len(item.source_page_ids),
            "matched_page_count": len(item.matched_page_ids),
            "occurrence_count": item.occurrence_count,
        }
        for item in corpus.query_coverage
    ]
    competitor_rows = [
        {
            "page_id": page.page_id,
            "url": page.url,
            "final_url": page.final_url,
            "host": urlsplit(page.final_url or page.url).hostname,
            "title": page.title,
            "fetch_status": page.fetch_status,
            "analysis_status": overall_analysis_status(
                page, languages_by_id[page.page_id], facts_by_id[page.page_id]
            ),
            "language": languages_by_id[page.page_id].language_code,
            "token_count": languages_by_id[page.page_id].token_count,
            "paragraph_count": languages_by_id[page.page_id].paragraph_count,
            "heading_count": sum(_heading_count(page.headings)),
            "fragment_count": len(documents_by_id[page.page_id].fragments),
        }
        for page in structures
    ]
    summary = {
        "page_count": len(structures),
        "successful_fetch_count": successful,
        "failed_fetch_count": len(structures) - successful,
        "analysis_statuses": _status_counts(competitor_rows),
        "hosts": domains,
        "languages": dict(corpus.language_declarations),
        "query_coverage": query_rows,
        "fact_candidate_count": sum(len(page.candidates) for page in facts),
        "top_terms": {
            "sort": ["collection_frequency:desc", "document_frequency:desc", "language:asc", "term:asc"],
            "total_count": len(terms),
            "shown_count": min(len(terms), SUMMARY_LIMIT),
            "full_data": "corpus.json:term_statistics",
            "items": [
                {
                    "language": item.language,
                    "term": item.term,
                    "collection_frequency": item.collection_frequency,
                    "document_frequency": item.document_frequency,
                }
                for item in terms[:SUMMARY_LIMIT]
            ],
        },
        "top_ngrams": {
            "sort": ["occurrence_count:desc", "document_frequency:desc", "language:asc", "n:asc", "term:asc"],
            "total_count": len(ngrams),
            "shown_count": min(len(ngrams), SUMMARY_LIMIT),
            "full_data": "corpus.json:ngram_statistics",
            "items": [
                {
                    "language": item.language,
                    "n": item.n,
                    "term": item.term,
                    "occurrence_count": item.occurrence_count,
                    "document_frequency": item.document_frequency,
                }
                for item in ngrams[:SUMMARY_LIMIT]
            ],
        },
        "data_index": "research/data_index.json",
    }
    corpus_summary = {
        "page_count": len(structures),
        "successful_fetch_count": successful,
        "language_declarations": dict(corpus.language_declarations),
        "token_count": sum(page.token_count or 0 for page in languages),
        "term_count": len(corpus.term_statistics),
        "ngram_count": len(corpus.ngram_statistics),
        "collocation_count": len(corpus.collocations),
        "keyness_count": len(corpus.keyness),
        "query_relevance_count": len(corpus.query_relevance),
        "fact_candidate_count": sum(len(page.candidates) for page in facts),
        "operation_statuses": dict(corpus.operation_statuses),
    }
    data_index = {
        "datasets": [
            {
                "path": path,
                "format": format_name,
                "unit": unit,
                "primary_id": primary_id,
                "related_ids": related_ids,
                "method": method,
                "limitations": limitations,
            }
            for path, format_name, unit, primary_id, related_ids, method, limitations in (
                ("pages.jsonl", "JSONL", "one page", "page_id", ("section_id", "fragment_id"), "Fetch provenance plus canonical visible text", "Extracted text is not raw HTML."),
                ("sections.jsonl", "JSONL", "one heading section or optional unheaded section", "section_id", ("page_id", "fragment_id"), "Heading order and text offsets into pages.full_text", "A null section order identifies unheaded content."),
                ("fragments.jsonl", "JSONL", "one recognized text block", "fragment_id", ("page_id", "section_id"), "Local HTML block extraction", "Recognized blocks only; use page full_text for complete extracted text."),
                ("language.jsonl", "JSONL", "one page", "page_id", ("section_order",), "Local language and lexical analysis; token offsets use normalized_text_within_section", "Resolve section_order through sections.jsonl; null is the optional unheaded section. Lemma availability depends on Simplemma language coverage."),
                ("facts.jsonl", "JSONL", "one candidate", "page_id + candidate.order", ("section_heading_order",), "Conservative surface/date patterns", "Candidates are not verified claims."),
                ("corpus.json", "JSON", "one corpus aggregate", "page_ids", ("page_id",), "Frequency, TF-IDF, BM25, PMI and overlap", "Full Keyness rows are in statistics/keyness.jsonl."),
                ("statistics/keyness.jsonl", "JSONL", "one page-term comparison", "page_id + term", ("language",), "Log-likelihood against rest of analyzed corpus", "Not a comparison with the language or web at large."),
                ("statistics/overlaps.jsonl", "JSONL", "one exact fragment duplicate group", "content_hash", ("page_id", "fragment_id"), "SHA-256 after whitespace collapse and casefold", "Exact normalized text evidence, not semantic or fuzzy similarity."),
                ("research/overview.md", "Markdown", "one deterministic overview", None, ("page_id",), "Template-generated", "Contains no LLM interpretation or recommendations."),
                ("research/summary.json", "JSON", "one compact summary", None, ("page_id",), "Deterministic top-N ordering", "Top-N subsets point to complete corpus data."),
                ("research/competitors.jsonl", "JSONL", "one analyzed page", "page_id", ("host",), "Observed page and analysis metadata", "Host is not registered-domain classification."),
                ("research/corpus_summary.json", "JSON", "one corpus summary", None, (), "Deterministic counts", "Does not evaluate content quality."),
                ("research/data_index.json", "JSON", "one dataset index", None, (), "Static artifact contracts", "Manifest checksums are authoritative for file integrity."),
            )
        ]
    }
    overview = _overview(structures, corpus, successful, query_rows)
    return {
        "research/overview.md": overview,
        "research/summary.json": summary,
        "research/competitors.jsonl": competitor_rows,
        "research/corpus_summary.json": corpus_summary,
        "research/data_index.json": data_index,
    }


def _heading_count(headings) -> list[int]:
    result = []
    for heading in headings:
        result.append(1 + sum(_heading_count(heading.children)))
    return result


def _status_counts(rows: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        status = str(row["analysis_status"])
        counts[status] = counts.get(status, 0) + 1
    return dict(sorted(counts.items()))


def _markdown_inline(value: str) -> str:
    return " ".join(value.replace("`", "'").split())


def _overview(structures, corpus, successful, queries) -> str:
    source_queries = {}
    for page in structures:
        for source in page.sources:
            source_queries.setdefault((source.cluster_id, source.query, source.geo, source.language), source)
    rows = [
        "# bref content research overview",
        "",
        "This deterministic report indexes observed competitor-page evidence. It does not interpret meaning or make content recommendations.",
        "",
        f"- Pages: {len(structures)} ({successful} fetched successfully; {len(structures) - successful} unsuccessful)",
        f"- Corpus operation statuses: {dict(corpus.operation_statuses)}",
        "- Queries:",
    ]
    rows.extend(
        f"  - {query} (cluster={cluster}, GEO={geo or 'unspecified'}, language={language or 'unspecified'})"
        for cluster, query, geo, language in sorted(
            source_queries, key=lambda item: tuple(value or "" for value in item)
        )
    )
    rows.extend([
        "",
        "## Competitor pages",
        *[
            f"- `{_markdown_inline(page.page_id)}` — {_markdown_inline(page.title or '(no title)')} — "
            f"{_markdown_inline(page.url)} ({page.fetch_status})"
            for page in structures
        ],
        "",
        "## Evidence and statistics",
        "- `pages.jsonl`: page metadata and complete extracted visible text.",
        "- `sections.jsonl`: heading hierarchy, optional unheaded section, and offsets into `pages.jsonl` full text.",
        "- `fragments.jsonl`: recognized source-text blocks with page/section IDs and offsets.",
        "- `structure.jsonl`: headings, links, controls, block observations, and structured-data observations.",
        "- `facts.jsonl`: bounded, unverified fact candidates; truncated contexts link back through page and section coordinates.",
        "- `language.jsonl`: language status, tokens, terms, n-grams, and query matches.",
        "- `corpus.json`: detailed corpus-relative TF-IDF, BM25, PMI, and overlap statistics; `statistics/keyness.jsonl` holds every Keyness row.",
        "- `research/data_index.json`: dataset purpose, paths, identifiers, methods, and limitations.",
        "",
        "TF-IDF and BM25 are lexical comparisons within this corpus, not Google ranking scores. PMI can be high for rare pairs; check their counts and document distribution. Keyness compares a page with the rest of this analyzed corpus, not the language or web at large. Unavailable lemmatization does not imply missing surface-token evidence.",
        "",
        "To recover source context, use `page_id` to locate the page row, then use `fragment_id` or section `char_start`/`char_end` offsets against that page's `full_text`.",
        "",
    ])
    return "\n".join(rows)
