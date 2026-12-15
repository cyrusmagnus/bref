"""Deterministic, compact research entry points for external analysis."""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from hashlib import sha256
from importlib import resources
from urllib.parse import urlsplit

import tldextract

from bref.analyze.corpus import CorpusAnalysis
from bref.analyze.document import CanonicalDocument
from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage, find_kwic_many
from bref.analyze.status import overall_analysis_status
from bref.analyze.structure import StructurePage

SUMMARY_LIMIT = 50


def build_research_artifacts(
    structures: tuple[StructurePage, ...],
    languages: tuple[LanguagePage, ...],
    facts: tuple[FactsPage, ...],
    corpus: CorpusAnalysis,
    documents: tuple[CanonicalDocument, ...],
    summary_limit: int = SUMMARY_LIMIT,
) -> dict[str, object]:
    if summary_limit < 1:
        raise ValueError("summary_limit must be a positive integer.")
    languages_by_id = {page.page_id: page for page in languages}
    facts_by_id = {page.page_id: page for page in facts}
    documents_by_id = {document.page_id: document for document in documents}
    keyphrases, keyphrase_statuses = _keyphrase_artifacts(
        languages, documents, summary_limit
    )
    evidence = _evidence_views(structures, facts, documents_by_id, languages_by_id)
    successful = sum(page.fetch_status == "success" for page in structures)
    term_key = lambda item: (
        -item.collection_frequency, -item.document_frequency,
        item.language, item.representation, item.term,
    )
    ngram_key = lambda item: (
        -item.occurrence_count, -item.document_frequency,
        item.language, item.representation, item.n, item.term,
    )
    terms = _top_n(
        (item for item in corpus.term_statistics if item.corpus_id is None),
        summary_limit,
        term_key,
    )
    term_count = sum(item.corpus_id is None for item in corpus.term_statistics)
    ngrams = _top_n(
        (item for item in corpus.ngram_statistics if item.corpus_id is None),
        summary_limit,
        ngram_key,
    )
    ngram_count = sum(item.corpus_id is None for item in corpus.ngram_statistics)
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
        "keyphrase_candidate_count": len(keyphrases),
        "top_terms": {
            "sort": ["collection_frequency:desc", "document_frequency:desc", "language:asc", "term:asc"],
            "sort_method": ["collection_frequency:desc", "document_frequency:desc", "language:asc", "representation:asc", "term:asc"],
            "total_count": term_count,
            "shown_count": min(term_count, summary_limit),
            "aggregation_scope": "all_languages_combined_not_comparable",
            "corpus_id": None,
            "content_scope": "all_languages_combined",
            "full_data": "corpus.json:term_statistics",
            "full_data_reference": "corpus.json:term_statistics",
            "items": [
                {
                    "language": item.language,
                    "representation": item.representation,
                    "term": item.term,
                    "collection_frequency": item.collection_frequency,
                    "document_frequency": item.document_frequency,
                }
                for item in terms[:summary_limit]
            ],
        },
        "top_terms_by_language": _top_by_language(
            corpus.term_statistics, summary_limit, "corpus.json:term_statistics",
            ["collection_frequency:desc", "document_frequency:desc", "term:asc"],
            term_key,
            lambda item: {
                "representation": item.representation,
                "term": item.term,
                "collection_frequency": item.collection_frequency,
                "document_frequency": item.document_frequency,
            },
        ),
        "top_ngrams": {
            "sort": ["occurrence_count:desc", "document_frequency:desc", "language:asc", "n:asc", "term:asc"],
            "sort_method": ["occurrence_count:desc", "document_frequency:desc", "language:asc", "representation:asc", "n:asc", "term:asc"],
            "total_count": ngram_count,
            "shown_count": min(ngram_count, summary_limit),
            "aggregation_scope": "all_languages_combined_not_comparable",
            "corpus_id": None,
            "content_scope": "all_languages_combined",
            "full_data": "corpus.json:ngram_statistics",
            "full_data_reference": "corpus.json:ngram_statistics",
            "items": [
                {
                    "language": item.language,
                    "representation": item.representation,
                    "n": item.n,
                    "term": item.term,
                    "occurrence_count": item.occurrence_count,
                    "document_frequency": item.document_frequency,
                }
                for item in ngrams[:summary_limit]
            ],
        },
        "top_ngrams_by_language": _top_by_language(
            corpus.ngram_statistics, summary_limit, "corpus.json:ngram_statistics",
            ["occurrence_count:desc", "document_frequency:desc", "n:asc", "term:asc"],
            ngram_key,
            lambda item: {
                "representation": item.representation,
                "n": item.n,
                "term": item.term,
                "occurrence_count": item.occurrence_count,
                "document_frequency": item.document_frequency,
            },
        ),
        "top_terms_by_corpus": _top_terms_by_corpus(corpus, summary_limit),
        "evidence": {name: {"observation_count": len(rows), "full_data_reference": f"research/evidence/{name}.jsonl"} for name, rows in evidence.items()},
        "data_index": "research/data_index.json",
    }
    corpus_summary = {
        "page_count": len(structures),
        "successful_fetch_count": successful,
        "language_declarations": dict(corpus.language_declarations),
        "token_count": sum(page.token_count or 0 for page in languages),
        "term_count": sum(item.corpus_id is None for item in corpus.term_statistics),
        "composite_term_statistic_count": sum(item.corpus_id is not None for item in corpus.term_statistics),
        "ngram_count": sum(item.corpus_id is None for item in corpus.ngram_statistics),
        "composite_ngram_statistic_count": sum(item.corpus_id is not None for item in corpus.ngram_statistics),
        "collocation_count": sum(item.corpus_id is None for item in corpus.collocations),
        "composite_collocation_count": sum(item.corpus_id is not None for item in corpus.collocations),
        "cooccurrence_count": len(corpus.cooccurrences),
        "corpus_definition_count": len(corpus.corpus_definitions),
        "scoped_term_count": len(corpus.scoped_term_statistics),
        "keyness_count": len(corpus.keyness),
        "query_relevance_count": len(corpus.query_relevance),
        "fact_candidate_count": sum(len(page.candidates) for page in facts),
        "keyphrase_candidate_count": len(keyphrases),
        "evidence_observation_counts": {name: len(rows) for name, rows in evidence.items()},
        "evidence_full_data_references": {name: f"research/evidence/{name}.jsonl" for name in evidence},
        "keyphrase_operation_statuses": keyphrase_statuses,
        "operation_statuses": dict(corpus.operation_statuses),
    }
    data_index = {
        "publication": {
            "manifest": "analysis.json",
            "generation_pointer": "generation_path",
            "immutable_artifact_path": "artifacts[].storage_path",
            "compatibility_alias": "artifacts[].filename",
            "commit_order": "publish generation, update aliases, atomically replace manifest last",
            "retention": "generations are retained and may be removed manually when unreferenced",
        },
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
                ("research/pages/<stable-page-hash>.md", "Markdown", "one successful or failed page with a canonical document", "page_id", ("url", "final_url"), "Frontmatter plus a dynamically fenced verbatim canonical visible-text block", "The Markdown page body is extracted text, not source HTML; the frontmatter includes its SHA-256 and code-point length."),
                ("research/structured_pages/<stable-page-hash>.md", "Markdown", "one canonical page with section and fragment references", "page_id", ("section_id", "fragment_id"), "Deterministic heading and fragment rendering from canonical document fragments", "A readable structural view; canonical text and manifest checksums remain authoritative."),
                ("research/evidence/commercial.jsonl", "JSONL", "one observed commercial evidence item", "page_id + source_id", ("candidate_id",), "Explicit price/quantity candidates and observed schema/control/contact/table evidence", "Numeric candidates are included only when currency/unit or commercial-context evidence is present."),
                ("research/evidence/authorship.jsonl", "JSONL", "one authorship-related metadata or structured-data observation", "page_id + source_id", ("source_artifact",), "Observed author metadata and raw structured data", "Presence does not verify authorship."),
                ("research/evidence/geo-aeo.jsonl", "JSONL", "one GEO/AEO-related structured-data observation", "page_id + source_id", ("source_artifact",), "Observed questions, section boundaries, definitions, quotes, facts, lists, tables and FAQ/Q&A/HowTo schema", "Observations are not ranked or interpreted; hreflang is separate international SEO metadata."),
                ("research/evidence/international-seo.jsonl", "JSONL", "one international SEO observation", "page_id + source_id", ("source_artifact",), "Observed hreflang metadata", "Hreflang is not evidence of generative-search optimization."),
                ("sections.jsonl", "JSONL", "one heading section or optional unheaded section", "section_id", ("page_id", "fragment_id"), "Heading order and text offsets into pages.full_text", "A null section order identifies unheaded content."),
                ("fragments.jsonl", "JSONL", "one structural or atomic text fragment", "fragment_id", ("page_id", "section_id", "child_fragment_ids"), "Canonical source spans with atomic/container roles", "Only atomic fragments form the non-overlapping text cover; structural containers may overlap descendants."),
                ("language.jsonl", "JSONL", "one page", "page_id", ("section_id", "fragment_id", "query_id", "occurrence_id"), "Local language/lexical analysis with normalized-section and canonical document spans", "Token section offsets remain normalized-local; document offsets are Unicode code points. Chinese/Japanese/Korean/Thai use dedicated local segmenters; other unspaced scripts may use a labeled grapheme fallback. Lemmatization depends on Simplemma coverage."),
                ("facts.jsonl", "JSONL", "one candidate", "page_id + candidate.order", ("section_heading_order",), "Conservative surface/date patterns", "Candidates are not verified claims."),
                ("corpus.json", "JSON", "one corpus aggregate", "page_ids", ("page_id",), "Frequency, TF-IDF, BM25, PMI, scoped corpora and overlap", "Scoped term records identify language/surface and zone/page membership; Full Keyness rows are in statistics/keyness.jsonl."),
                ("statistics/keyness.jsonl", "JSONL", "one page-term comparison", "page_id + term", ("language",), "Log-likelihood against rest of analyzed corpus", "Not a comparison with the language or web at large."),
                ("statistics/overlaps.jsonl", "JSONL", "one exact duplicate group or fuzzy candidate pair", "content_hash or fragment_ids", ("page_id", "fragment_id"), "Exact SHA-256 and RapidFuzz ratio candidate matches", "Fuzzy rows use shingle candidate generation; similarity is not semantic equivalence."),
                ("research/keyphrases.jsonl", "JSONL", "one YAKE phrase candidate", "candidate_id", ("page_id", "section_id", "occurrence_ids"), "YAKE on canonical page/main/section text with exact KWIC linking when available", "Lower scores rank higher; unlinked scores are retained without fabricated occurrence IDs."),
                ("research/analysis_status.json", "JSON", "per-operation research status and coverage", "operation_name", ("page_id", "dataset_reference"), "Status and coverage derived from page and artifact availability", "An empty evidence set may still have computed status."),
                ("research/keyphrase_status.jsonl", "JSONL", "one page keyphrase-operation status", "page_id", ("language",), "YAKE availability/status per page", "Unsupported stopword languages are reported, not silently analyzed using an unrelated stopword list."),
                ("research/overview.md", "Markdown", "one deterministic overview", None, ("page_id",), "Template-generated", "Contains no LLM interpretation or recommendations."),
                ("research/summary.json", "JSON", "one compact summary", None, ("page_id",), "Deterministic configurable top-N ordering with per-language term/ngram previews", "Per-language previews point to complete corpus data; legacy all-language previews are explicitly marked non-comparable."),
                ("research/competitors.jsonl", "JSONL", "one analyzed page", "page_id", ("host",), "Observed page and analysis metadata", "Host is not registered-domain classification."),
                ("research/corpus_summary.json", "JSON", "one corpus summary", None, (), "Deterministic counts", "Does not evaluate content quality."),
                ("research/data_index.json", "JSON", "one dataset index", None, (), "Static artifact contracts", "Manifest checksums are authoritative for file integrity."),
                ("research/page_index.json", "JSON", "one page-to-record offset index", "page_id", ("artifact filename", "byte offset", "record byte length"), "Exact byte offsets into newline-terminated JSONL files", "Offsets are byte-based and valid only for the artifact bytes covered by the manifest SHA-256."),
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
        "research/keyphrases.jsonl": keyphrases,
        "research/keyphrase_status.jsonl": keyphrase_statuses,
        "research/analysis_status.json": _research_operation_statuses(structures, languages, corpus, keyphrase_statuses, evidence, documents_by_id),
        "research/evidence/commercial.jsonl": evidence["commercial"],
        "research/evidence/authorship.jsonl": evidence["authorship"],
        "research/evidence/geo-aeo.jsonl": evidence["geo-aeo"],
        "research/evidence/international-seo.jsonl": evidence["international-seo"],
        **_page_markdown_artifacts(structures, documents_by_id, languages_by_id),
    }


def _sentence_spans(text, start, end):
    segment = text[start:end]
    result = []
    cursor = 0
    for boundary in re.finditer(r"(?<=[.!?。！？؟])\s+", segment):
        left = cursor
        right = boundary.start()
        while left < right and segment[left].isspace(): left += 1
        while right > left and segment[right - 1].isspace(): right -= 1
        if left < right: result.append((start + left, start + right, segment[left:right]))
        cursor = boundary.end()
    left, right = cursor, len(segment)
    while left < right and segment[left].isspace(): left += 1
    while right > left and segment[right - 1].isspace(): right -= 1
    if left < right: result.append((start + left, start + right, segment[left:right]))
    return result


def _evidence_views(structures, facts, documents_by_id=None, languages_by_id=None):
    fact_rows = {page.page_id: page for page in facts}
    documents_by_id = documents_by_id or {}
    languages_by_id = languages_by_id or {}
    evidence = {"commercial": [], "authorship": [], "geo-aeo": [], "international-seo": []}
    commercial_kinds = {"price", "currency", "quantity"}
    geo_types = {"FAQPage", "QAPage", "HowTo"}
    commercial_types = {"Product", "Offer", "Service", "Review", "AggregateRating", "LocalBusiness"}
    for page in structures:
        doc = documents_by_id.get(page.page_id)
        lang = languages_by_id.get(page.page_id)
        language = lang.language_code if lang else page.declared_language
        def observe(kind, source_id, source_artifact, method, *, section_id=None, fragment_id=None, start=None, end=None, zone=None, raw=None, _page_id=page.page_id, _language=language, **extra):
            row = {"observation_id": f"{_page_id}:{kind}:{source_id}", "page_id": _page_id,
                   "section_id": section_id, "fragment_id": fragment_id, "sentence_id": extra.pop("sentence_id", None),
                   "observation_type": kind, "extraction_method": method, "language": _language,
                   "content_zone": zone, "source_artifact": source_artifact, "source_id": source_id}
            if start is not None: row.update(document_char_start=start, document_char_end=end)
            if raw is not None: row["raw_value"] = raw
            row.update(extra)
            evidence["geo-aeo"].append(row)
        for candidate in fact_rows[page.page_id].candidates:
            commercial_context = bool(re.search(r"\b(price|cost|fee|rating|score|cena|koszt|цена|стоимость)\b", candidate.context, re.IGNORECASE))
            if candidate.kind in commercial_kinds or candidate.kind == "numeric" and (candidate.currency or candidate.unit or commercial_context):
                evidence["commercial"].append({"page_id": page.page_id, "source_id": candidate.candidate_id,
                    "source_artifact": "facts.jsonl", "candidate_id": candidate.candidate_id,
                    "observation_type": "explicit_price_or_quantity_candidate", "extraction_method": candidate.method,
                    "kind": candidate.kind, "raw_value": candidate.text, "normalized_value": candidate.normalized_value,
                    "currency": candidate.currency, "unit": candidate.unit,
                    "normalization_status": candidate.normalization_status, "context": candidate.context,
                    "section_id": candidate.section_id, "fragment_id": candidate.fragment_id,
                    "document_char_start": candidate.document_char_start, "document_char_end": candidate.document_char_end})
            if doc and candidate.kind in {"numeric", "price", "currency", "quantity", "percentage", "numeric_range"}:
                observe("numeric_candidate", candidate.candidate_id or str(candidate.order), "facts.jsonl", candidate.method,
                        section_id=candidate.section_id, fragment_id=candidate.fragment_id,
                        start=candidate.document_char_start, end=candidate.document_char_end, zone=candidate.zone,
                        raw=candidate.text, normalization_status=candidate.normalization_status,
                        normalized_value=candidate.normalized_value)
            if doc and candidate.kind == "date_time":
                evidence["authorship"].append({"page_id": page.page_id, "source_id": candidate.candidate_id,
                    "source_artifact": "facts.jsonl", "observation_type": "date_candidate",
                    "extraction_method": candidate.method, "raw_value": candidate.text,
                    "section_id": candidate.section_id, "fragment_id": candidate.fragment_id,
                    "document_char_start": candidate.document_char_start, "document_char_end": candidate.document_char_end,
                    "normalization_status": candidate.normalization_status})
        for item in page.metadata:
            if item.name in {"author", "article:author", "og:article:author", "publisher", "article:publisher", "date", "datepublished", "article:published_time", "datecreated", "datemodified", "article:modified_time", "editor"}:
                evidence["authorship"].append({"page_id": page.page_id, "source_id": f"{page.page_id}:metadata:{item.order}",
                    "source_artifact": "structure.jsonl:metadata", "observation_type": item.name,
                    "extraction_method": item.source, "source": item.source, "raw_value": item.value,
                    "resolved_value": item.resolved_value})
            if item.name == "hreflang":
                evidence["international-seo"].append({"page_id": page.page_id,
                    "source_id": f"{page.page_id}:metadata:{item.order}", "source_artifact": "structure.jsonl:metadata",
                    "observation_type": "hreflang", "extraction_method": item.source,
                    "raw_value": item.value, "resolved_value": item.resolved_value})
        for control in page.controls:
            evidence["commercial"].append({"page_id": page.page_id, "source_id": control.control_id,
                "source_artifact": "structure.jsonl:controls", "extraction_method": "canonical_control_observation",
                "observation_type": "form_or_button", "tag": control.tag, "labels": control.labels,
                "fragment_id": None, "reason_no_text_fragment": "control text was not linked to a canonical fragment"})
        for link in page.links:
            if link.link_type in {"email", "phone", "tel"} or link.href.startswith(("mailto:", "tel:")):
                evidence["commercial"].append({"page_id": page.page_id, "source_id": link.link_id,
                    "source_artifact": "structure.jsonl:links", "extraction_method": "canonical_link_observation",
                    "observation_type": "contact_link", "raw_value": link.href, "link_text": link.text,
                    "fragment_id": link.fragment_id, "section_id": link.section_id})
            if "author" in link.rel or link.registered_domain:
                evidence["authorship"].append({"page_id": page.page_id, "source_id": link.link_id,
                    "source_artifact": "structure.jsonl:links", "extraction_method": "canonical_link_observation",
                    "observation_type": "author_link" if "author" in link.rel else "external_source_link",
                    "raw_value": link.href, "link_text": link.text, "section_id": link.section_id,
                    "fragment_id": link.fragment_id, "registered_domain": link.registered_domain})
        for table in page.tables:
            evidence["commercial"].append({"page_id": page.page_id, "source_id": table.table_id,
                "source_artifact": "structure.jsonl:tables", "extraction_method": "canonical_table_observation",
                "observation_type": "table_candidate", "fragment_ids": table.fragment_ids,
                "section_id": table.section_id})
        for listing in page.lists:
            observe("ordered_list" if listing.kind in {"ordered", "ol"} else "unordered_list", listing.list_id,
                    "structure.jsonl:lists", "canonical_list_observation", section_id=listing.section_id,
                    item_ids=tuple(item.item_id for item in listing.items), parent_list_id=listing.parent_list_id,
                    parent_item_id=listing.parent_item_id)
        for item in page.structured_data:
            types = _structured_types(item.data)
            if types.intersection({"Person", "Organization"}) or _contains_key(item.data, "author") or _contains_key(item.data, "publisher"):
                evidence["authorship"].append({"page_id": page.page_id, "source_id": f"{page.page_id}:structured:{item.order}",
                    "source_artifact": "structure.jsonl:structured_data", "observation_type": "authorship_schema",
                    "extraction_method": item.format, "types": tuple(sorted(types)), "raw_value": item.data})
            if types.intersection(commercial_types):
                evidence["commercial"].append({"page_id": page.page_id, "source_id": f"{page.page_id}:structured:{item.order}",
                    "source_artifact": "structure.jsonl:structured_data", "extraction_method": item.format,
                    "observation_type": "commercial_schema", "types": tuple(sorted(types.intersection(commercial_types)),),
                    "raw_value": item.data})
            if types.intersection(geo_types) or _contains_key(item.data, "speakable"):
                evidence["geo-aeo"].append({"page_id": page.page_id, "source_id": f"{page.page_id}:structured:{item.order}",
                    "source_artifact": "structure.jsonl:structured_data", "extraction_method": item.format,
                    "observation_type": "faq_schema" if "FAQPage" in types else "question_answer_schema",
                    "types": tuple(sorted(types)), "raw_value": item.data})
        if doc is None: continue
        fragments = {item.fragment_id: item for item in doc.fragments}
        for section in doc.sections:
            if section.heading.strip().endswith("?"):
                observe("question_heading", section.section_id, "sections.jsonl", "question_mark_in_heading",
                        section_id=section.section_id, raw=section.heading)
            paragraphs = sorted((fragments[fragment_id] for fragment_id in section.fragment_ids
                if fragment_id in fragments and fragments[fragment_id].dom_tag.lower() == "p"),
                key=lambda item: (item.char_start, item.order))
            for kind, fragment in (("section_first_paragraph", paragraphs[0]) if paragraphs else (None, None),
                                   ("section_last_paragraph", paragraphs[-1]) if paragraphs else (None, None)):
                if fragment:
                    observe(kind, fragment.fragment_id, "fragments.jsonl", "document_section_order",
                            section_id=section.section_id, fragment_id=fragment.fragment_id,
                            start=fragment.char_start, end=fragment.char_end, zone=fragment.zone, raw=fragment.text)
            sentences = [(fragment, start, end, raw) for fragment in paragraphs
                         for start, end, raw in _sentence_spans(doc.text, fragment.char_start, fragment.char_end)]
            for kind, sentence in (("section_first_sentence", sentences[0]) if sentences else (None, None),
                                   ("section_last_sentence", sentences[-1]) if sentences else (None, None)):
                if sentence:
                    fragment, start, end, raw = sentence
                    observe(kind, fragment.fragment_id, "fragments.jsonl", "canonical_sentence_boundary",
                            section_id=section.section_id, fragment_id=fragment.fragment_id,
                            start=start, end=end, zone=fragment.zone, raw=raw)
            for fragment, start, end, raw in sentences:
                if raw.endswith(("?", "？", "؟")):
                    observe("question_sentence", fragment.fragment_id, "fragments.jsonl", "question_mark_in_sentence",
                            section_id=section.section_id, fragment_id=fragment.fragment_id,
                            start=start, end=end, zone=fragment.zone, raw=raw)
        page_domain = tldextract.extract(urlsplit(page.url).hostname or "").top_domain_under_public_suffix
        for link in page.links:
            anchor = fragments.get(link.fragment_id)
            if anchor and link.registered_domain and link.registered_domain != page_domain:
                paragraph = next((item for item in doc.fragments if item.dom_tag.lower() == "p"
                                  and item.char_start <= anchor.char_start and anchor.char_end <= item.char_end), anchor)
                observe("external_link_sentence", link.link_id or link.href, "structure.jsonl:links+fragments.jsonl",
                        "external_link_with_canonical_paragraph", section_id=link.section_id,
                        fragment_id=paragraph.fragment_id, start=paragraph.char_start, end=paragraph.char_end,
                        zone=paragraph.zone, raw=doc.text[paragraph.char_start:paragraph.char_end], href=link.href)
        for fragment in doc.fragments:
            if not fragment.is_atomic or not fragment.text.strip(): continue
            tag = fragment.dom_tag.lower()
            kind = {"dt": "definition_term", "dd": "definition_description", "summary": "details_summary",
                    "blockquote": "quote", "q": "quote"}.get(tag)
            if kind:
                observe(kind, fragment.fragment_id, "fragments.jsonl", f"canonical_{tag}_fragment",
                        section_id=fragment.section_id, fragment_id=fragment.fragment_id,
                        start=fragment.char_start, end=fragment.char_end, zone=fragment.zone, raw=fragment.text)
            if tag == "p" and len(fragment.text.strip()) <= 160:
                observe("short_text_block", fragment.fragment_id, "fragments.jsonl", "canonical_paragraph_length",
                        section_id=fragment.section_id, fragment_id=fragment.fragment_id,
                        start=fragment.char_start, end=fragment.char_end, zone=fragment.zone, raw=fragment.text)
            if tag in {"p", "h1", "h2", "h3", "h4", "h5", "h6"}:
                for sentence in re.finditer(r"[^.!?؟。！？]+[.!?؟。！？]?", fragment.text):
                    text = sentence.group().strip()
                    if not text: continue
                    start = fragment.char_start + sentence.start() + len(sentence.group()) - len(sentence.group().lstrip())
                    if text.endswith("?"):
                        sentence_id = f"{page.page_id}:sentence:{start}:{start+len(text)}"
                        observe("question_sentence", sentence_id, "fragments.jsonl", "surface_question_boundary",
                                section_id=fragment.section_id, fragment_id=fragment.fragment_id,
                                start=start, end=start+len(text), zone=fragment.zone, raw=text, sentence_id=sentence_id)
        for table in page.tables:
            observe("table", table.table_id, "structure.jsonl:tables", "canonical_table_observation",
                    section_id=table.section_id, fragment_ids=table.fragment_ids,
                    row_count=table.row_count, column_count=table.column_count)
    return evidence


def _structured_types(value):
    found = set()
    if isinstance(value, Mapping):
        types = value.get("@type", ())
        found.update((types,) if isinstance(types, str) else types if isinstance(types, (list, tuple)) else ())
        for child in value.values():
            found.update(_structured_types(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            found.update(_structured_types(child))
    return {item for item in found if isinstance(item, str)}


def _contains_key(value, target):
    if isinstance(value, Mapping):
        return any(
            str(key).casefold() == target.casefold() or _contains_key(child, target)
            for key, child in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_key(child, target) for child in value)
    return False


def _page_markdown_artifacts(structures, documents_by_id, languages_by_id):
    artifacts = {}
    for page in structures:
        document = documents_by_id.get(page.page_id)
        if document is None:
            continue
        text = document.text
        fence_length = max((len(run) for run in re.findall(r"`+", text)), default=0) + 1
        fence = "`" * max(3, fence_length)
        filename = sha256(page.page_id.encode("utf-8")).hexdigest()[:16] + ".md"
        language = languages_by_id[page.page_id]
        content = (
            "---\n"
            f"page_id: {json.dumps(page.page_id, ensure_ascii=False)}\n"
            f"url: {json.dumps(page.url, ensure_ascii=False)}\n"
            f"final_url: {json.dumps(page.final_url, ensure_ascii=False)}\n"
            f"language: {json.dumps(language.language_code, ensure_ascii=False)}\n"
            f"visible_text_characters: {len(text)}\n"
            f"visible_text_sha256: {sha256(text.encode('utf-8')).hexdigest()}\n"
            "---\n\n"
            "## Extracted visible text\n\n"
            f"{fence}text\n{text}\n{fence}\n"
        )
        artifacts[f"research/pages/{filename}"] = content

        provenance = [{"cluster_id": source.cluster_id, "query": source.query, "geo": source.geo,
                       "language": source.language, "serp_rank": source.serp_rank, "serp_page": source.serp_page}
                      for source in page.sources]
        structured = ["---", f"page_id: {json.dumps(page.page_id, ensure_ascii=False)}",
                      f"url: {json.dumps(page.url, ensure_ascii=False)}",
                      f"final_url: {json.dumps(page.final_url, ensure_ascii=False)}",
                      f"title: {json.dumps(page.title, ensure_ascii=False)}",
                      f"meta_description: {json.dumps(page.meta_description, ensure_ascii=False)}",
                      f"language: {json.dumps(language.language_code, ensure_ascii=False)}",
                      f"serp_provenance: {json.dumps(provenance, ensure_ascii=False)}", "---", ""]
        structured.extend(_render_structured_page(page, document))
        structured_filename = sha256(page.page_id.encode("utf-8")).hexdigest()[:16] + ".md"
        artifacts[f"research/structured_pages/{structured_filename}"] = "\n".join(structured).rstrip() + "\n"
    return artifacts


def _render_structured_page(page, document):
    fragments = {item.fragment_id: item for item in document.fragments}
    list_item_fragments = {fragment_id for listing in page.lists for fragment_id in listing.fragment_ids}
    table_fragments = {fragment_id for table in page.tables for fragment_id in table.fragment_ids}
    blocks = []
    for fragment in document.fragments:
        tag = fragment.dom_tag.lower()
        if tag in {"li", "td", "th"} or fragment.fragment_id in list_item_fragments | table_fragments:
            continue
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "pre", "blockquote", "dt", "dd", "figcaption", "address"} or tag == "#text" and not any(
            parent.char_start <= fragment.char_start and fragment.char_end <= parent.char_end
            for parent in document.fragments if parent.fragment_id != fragment.fragment_id
            and parent.dom_tag.lower() in {"p", "pre", "blockquote", "dt", "dd", "figcaption", "h1", "h2", "h3", "h4", "h5", "h6"}
        ):
            blocks.append((fragment.char_start, "fragment", fragment))
    for listing in page.lists:
        if listing.parent_list_id is None:
            positions = [fragments[item].char_start for item in listing.fragment_ids if item in fragments]
            blocks.append((min(positions, default=10**12), "list", listing))
    for table in page.tables:
        positions = [fragments[item].char_start for item in table.fragment_ids if item in fragments]
        blocks.append((min(positions, default=10**12), "table", table))
    blocks.sort(key=lambda row: (row[0], getattr(row[2], "order", 0)))

    def inline(fragment):
        text = document.text[fragment.char_start:fragment.char_end]
        descendants = {fragment.fragment_id}
        pending = list(fragment.child_fragment_ids)
        while pending:
            child_id = pending.pop()
            if child_id not in descendants:
                descendants.add(child_id)
                child = fragments.get(child_id)
                if child:
                    pending.extend(child.child_fragment_ids)
        contained = [link for link in page.links if link.fragment_id in descendants and link.text and link.text in text]
        for link in sorted(contained, key=lambda item: text.find(item.text), reverse=True):
            target = link.resolved_url or link.href
            if urlsplit(target).scheme.lower() in {"http", "https", "mailto", "tel"}:
                replacement = f"[{link.text}]({target})"
                position = text.find(link.text)
                text = text[:position] + replacement + text[position + len(link.text):]
        return text.strip()

    def render_list(listing, depth=0):
        output = []
        children_by_item = {}
        for child in page.lists:
            if child.parent_list_id == listing.list_id and child.parent_item_id:
                children_by_item.setdefault(child.parent_item_id, []).append(child)
        for index, item in enumerate(sorted(listing.items, key=lambda item: item.order), start=listing.start or 1):
            marker = f"{index}. " if listing.kind in {"ol", "ordered", "numbered"} else "- "
            output.append("  " * depth + marker + item.text.strip())
            for child in sorted(children_by_item.get(item.item_id, ()), key=lambda row: row.order):
                output.extend(render_list(child, depth + 1))
        return output

    def render_table(table):
        if table.caption:
            prefix = [f"**{table.caption}**", ""]
        else:
            prefix = []
        cells = [cell for row in table.rows for cell in row]
        if any(cell.row_span > 1 or cell.column_span > 1 for cell in cells):
            rows = ["<table>"]
            for row in table.rows:
                rows.append("  <tr>")
                for cell in row:
                    tag = "th" if cell.kind in {"header", "th"} else "td"
                    attrs = f' rowspan="{cell.row_span}"' if cell.row_span > 1 else ""
                    attrs += f' colspan="{cell.column_span}"' if cell.column_span > 1 else ""
                    rows.append(f"    <{tag}{attrs}>{cell.text}</{tag}>")
                rows.append("  </tr>")
            rows.append("</table>")
            return prefix + rows
        matrix = [[cell.text.replace("|", "\\|").replace("\n", " ") for cell in row] for row in table.rows]
        if not matrix:
            return prefix
        width = max(len(row) for row in matrix)
        matrix = [row + [""] * (width-len(row)) for row in matrix]
        return prefix + ["| " + " | ".join(matrix[0]) + " |", "| " + " | ".join("---" for _ in range(width)) + " |"] + ["| " + " | ".join(row) + " |" for row in matrix[1:]]

    output = []
    for _, kind, item in blocks:
        if kind == "list":
            rendered = render_list(item)
            if rendered:
                output.extend([f"<!-- section_id={item.section_id} list_id={item.list_id} zone=unknown -->", *rendered, ""])
            continue
        if kind == "table":
            output.extend([f"<!-- section_id={item.section_id} table_id={item.table_id} zone=unknown -->", *render_table(item), ""])
            continue
        fragment = item
        text = inline(fragment)
        if not text:
            continue
        tag = fragment.dom_tag.lower()
        if tag.startswith("h") and len(tag) == 2 and tag[1].isdigit():
            text = "#" * int(tag[1]) + " " + text
        elif tag in {"dt"}:
            text = f"**{text}**"
        elif tag in {"blockquote"}:
            text = "\n".join("> " + line for line in text.splitlines())
        elif tag == "pre":
            fence = "`" * max(3, max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)
            text = f"{fence}text\n{text}\n{fence}"
        output.extend([f"<!-- section_id={fragment.section_id} fragment_id={fragment.fragment_id} zone={fragment.zone} -->", text, ""])
    return output


def _top_n(items, limit, key):
    rows = []
    for item in items:
        rows.append(item)
        if len(rows) >= limit * 2:
            rows.sort(key=key)
            del rows[limit:]
    return sorted(rows, key=key)[:limit]


def _top_by_language(items, limit, full_data_reference, sort_method, key, serialize):
    groups = defaultdict(list)
    counts = Counter()
    for item in items:
        if item.corpus_id is None:
            counts[item.language] += 1
            rows = groups[item.language]
            rows.append(item)
            if len(rows) >= limit * 2:
                rows.sort(key=key)
                del rows[limit:]
    return {
        language: {
            "sort_method": sort_method,
            "total_count": counts[language],
            "shown_count": min(counts[language], limit),
            "full_data_reference": full_data_reference,
            "language": language,
            "corpus_id": None,
            "aggregation_scope": "language_group",
            "content_scope": "all_extracted_content",
            "items": [serialize(item) for item in sorted(groups[language], key=key)[:limit]],
        }
        for language in sorted(counts)
    }


def _keyphrase_artifacts(languages, documents, limit):
    from yake import KeywordExtractor

    documents_by_id = {document.page_id: document for document in documents}
    candidates = []
    statuses = []
    parameters = {
        "n": 5,
        "dedup_lim": 0.9,
        "dedup_func": "seqm",
        "window_size": 1,
        "top_per_scope": limit,
        "lemmatize": False,
        "segment_unit": "existing_language_tokens",
        "score_direction": "lower_is_better",
    }
    stopword_root = resources.files("yake").joinpath("core", "StopwordsList")
    for page in languages:
        language = (page.language_code or "").split("-")[0].lower()
        stopword_file = stopword_root.joinpath(f"stopwords_{language}.txt")
        if page.tokens is None:
            statuses.append({"page_id": page.page_id, "language": language or None, "status": "unavailable", "reason": "tokens_unavailable"})
            continue
        if not stopword_file.is_file():
            statuses.append({"page_id": page.page_id, "language": language or None, "status": "unsupported_language", "reason": "no_language_specific_yake_stopwords"})
            continue
        if not page.tokens:
            statuses.append({"page_id": page.page_id, "language": language, "status": "no_tokens", "reason": None})
            continue

        document = documents_by_id.get(page.page_id)
        if document is None:
            statuses.append({"page_id": page.page_id, "language": language, "status": "failed", "reason": "canonical_document_missing"})
            continue
        try:
            extractor = KeywordExtractor(
                lan=language,
                n=parameters["n"],
                dedup_lim=parameters["dedup_lim"],
                dedup_func=parameters["dedup_func"],
                window_size=parameters["window_size"],
                top=limit,
                lemmatize=False,
            )
            token_by_order = {token.order: token for token in page.tokens}
            scopes = [("page", None, page.tokens)]
            scopes.append(("main_content", None, tuple(token for token in page.tokens if token.zone == "main")))
            section_ids = tuple(dict.fromkeys(token.section_id for token in page.tokens))
            scopes.extend(
                ("section", section_id, tuple(token for token in page.tokens if token.section_id == section_id))
                for section_id in section_ids
            )
            page_candidates = []
            unlinked_phrase_count = 0
            sections_by_id = {section.section_id: section for section in document.sections}
            unlinked_phrases = []
            scoped_phrases = []
            for scope, section_id, selected_tokens in scopes:
                if scope == "page":
                    scope_text = document.text
                elif scope == "section":
                    section = sections_by_id.get(section_id)
                    scope_text = document.text[section.char_start:section.char_end] if section else ""
                else:
                    main = sorted((fragment for fragment in document.fragments if fragment.is_atomic and fragment.zone == "main"), key=lambda item: (item.char_start, item.order))
                    scope_text = "\n\n".join(document.text[item.char_start:item.char_end] for item in main)
                scoped_phrases.extend(
                    (scope, section_id, " ".join(phrase.split()), float(score))
                    for phrase, score in extractor.extract_keywords(scope_text)
                    if phrase.strip()
                )
            occurrences_by_phrase = find_kwic_many(
                page,
                tuple(dict.fromkeys(item[2] for item in scoped_phrases)),
                representation="surface",
                document_text=document.text,
            )
            for scope, section_id, phrase, score in scoped_phrases:
                occurrences = occurrences_by_phrase[phrase]
                if scope == "main_content":
                    occurrences = tuple(
                        occurrence for occurrence in occurrences
                        if all(
                            token_by_order.get(order) is not None
                            and token_by_order[order].zone == "main"
                            for order in range(occurrence.token_start, occurrence.token_end)
                        )
                    )
                elif scope == "section":
                    occurrences = tuple(
                        occurrence for occurrence in occurrences
                        if occurrence.section_id == section_id
                    )
                if not occurrences:
                    unlinked_phrase_count += 1
                    unlinked_phrases.append({
                        "scope": scope,
                        "section_id": section_id if scope == "section" else None,
                        "phrase": phrase,
                        "score": score,
                        "method": "yake.KeywordExtractor",
                        "parameters": parameters,
                        "reason": "no_exact_surface_occurrence",
                    })
                identity = f"{page.page_id}:{scope}:{section_id or ''}:{phrase.casefold()}"
                candidate_id = f"keyphrase:{sha256(identity.encode('utf-8')).hexdigest()[:20]}"
                page_candidates.append({
                    "candidate_id": candidate_id,
                    "page_id": page.page_id,
                    "scope": scope,
                    "section_id": section_id if scope == "section" else None,
                    "language": language,
                    "phrase": phrase,
                    "score": score,
                    "score_direction": "lower_is_better",
                    "status": "linked" if occurrences else "unlinked",
                    "method": "yake.KeywordExtractor",
                    "parameters": parameters,
                    "tokenizer_method": page.tokenizer_method,
                    "occurrence_count": len(occurrences),
                    "occurrence_ids": tuple(item.occurrence_id for item in occurrences),
                })
            candidates.extend(page_candidates)
            statuses.append({
                "page_id": page.page_id,
                "language": language,
                "status": "computed",
                "candidate_count": len(page_candidates),
                "unlinked_phrase_count": unlinked_phrase_count,
                "unlinked_phrases": unlinked_phrases,
                "parameters": parameters,
                "reason": None,
            })
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            statuses.append({
                "page_id": page.page_id,
                "language": language,
                "status": "failed",
                "reason": type(error).__name__,
            })
    return candidates, statuses


def _top_terms_by_corpus(corpus: CorpusAnalysis, limit: int) -> list[dict[str, object]]:
    terms_by_corpus = defaultdict(list)
    term_counts = Counter()
    sort_key = lambda item: (-item.frequency, -item.document_frequency, item.term)
    for item in corpus.scoped_term_statistics:
        key = (item.scope, item.key, item.token_representation)
        term_counts[key] += 1
        rows = terms_by_corpus[key]
        rows.append(item)
        if len(rows) >= limit * 2:
            rows.sort(key=sort_key)
            del rows[limit:]
    definitions = {
        (item.scope, item.key, item.token_representation): item
        for item in corpus.corpus_definitions
    }
    results = []
    for key in sorted(definitions):
        rows = sorted(terms_by_corpus.get(key, ()), key=sort_key)[:limit]
        total_term_count = term_counts[key]
        definition = definitions[key]
        results.append({
            "scope": definition.scope,
            "key": definition.key,
            "corpus_id": getattr(definition, "corpus_id", None),
            "cluster_id": getattr(definition, "cluster_id", None),
            "geo": getattr(definition, "geo", None),
            "query_language": getattr(definition, "query_language", None),
            "document_language": getattr(definition, "document_language", None),
            "content_scope": getattr(definition, "content_scope", definition.scope),
            "query_ids": getattr(definition, "query_ids", ()),
            "document_count": getattr(definition, "document_count", len(definition.page_ids)),
            "registered_domain_count": getattr(definition, "registered_domain_count", 0),
            "lemmatization_coverage": getattr(definition, "lemmatization_coverage", None),
            "representation": definition.token_representation,
            "token_representation": definition.token_representation,
            "page_ids": definition.page_ids,
            "page_count": len(definition.page_ids),
            "token_count": definition.token_count,
            "total_term_count": total_term_count,
            "shown_count": min(total_term_count, limit),
            "sort_method": ["frequency:desc", "document_frequency:desc", "term:asc"],
            "full_data_reference": "corpus.json:scoped_term_statistics",
            "items": [
                {
                    "term": item.term,
                    "frequency": item.frequency,
                    "document_frequency": item.document_frequency,
                    "idf": getattr(item, "idf", None),
                    "tf_idf": getattr(item, "tf_idf", ()),
                    "page_ids": item.page_ids,
                }
                for item in rows[:limit]
            ],
        })
    return results


def _heading_count(headings) -> list[int]:
    result = []
    for heading in headings:
        result.append(1 + sum(_heading_count(heading.children)))
    return result


def _research_operation_statuses(structures, languages, corpus, keyphrase_statuses, evidence, documents_by_id):
    page_ids = tuple(page.page_id for page in structures)
    failures = sum(page.fetch_status != "success" or page.ingest_error is not None or bool(page.extraction_errors) for page in structures)
    tokens = sum(page.tokens is not None for page in languages)
    evidence_statuses = {
        name: {"status": "partial" if failures else "computed", "observation_count": len(rows),
               "page_count": len({row.get("page_id") for row in rows}),
               "full_data_reference": f"research/evidence/{name}.jsonl"}
        for name, rows in evidence.items()
    }
    statuses = _status_counts(keyphrase_statuses)
    yake = "unavailable" if not statuses else "partial" if any(
        key in statuses for key in ("unavailable", "failed", "unsupported_language")
    ) else "computed"
    return {
        "page_count": len(page_ids),
        "operation_statuses": {
            **dict(corpus.operation_statuses), "yake": yake,
            "kwic": "unavailable" if not tokens else "partial" if tokens < len(languages) else "computed",
            "structured_markdown": "partial" if len(documents_by_id) < len(page_ids) else "computed",
            **{f"{name}_evidence": item["status"] for name, item in evidence_statuses.items()},
        },
        "evidence": evidence_statuses,
        "yake_page_status_counts": statuses,
        "coverage": {"tokenized_pages": tokens, "structured_markdown_pages": len(documents_by_id),
                     "complete_structure_pages": len(page_ids) - failures},
    }


def _status_counts(rows: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("analysis_status", row.get("status", "unavailable")))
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
        "- `research/keyphrases.jsonl`: deterministic YAKE candidates with linked exact token-occurrence IDs; `research/keyphrase_status.jsonl` records unsupported/failed pages.",
        "- `corpus.json`: detailed corpus-relative TF-IDF, BM25, PMI, and overlap statistics; `statistics/keyness.jsonl` holds every Keyness row.",
        "- `statistics/overlaps.jsonl`: exact fragment duplicates and RapidFuzz near-duplicate candidates, clearly method-tagged.",
        "- `research/data_index.json`: dataset purpose, paths, identifiers, methods, and limitations.",
        "",
        "TF-IDF and BM25 are lexical comparisons within this corpus, not Google ranking scores. PMI can be high for rare pairs; check their counts and document distribution. Keyness compares a page with the rest of this analyzed corpus, not the language or web at large. Unavailable lemmatization does not imply missing surface-token evidence.",
        "",
        "To recover source context, use `page_id` to locate the page row, then use `fragment_id` or section `char_start`/`char_end` offsets against that page's `full_text`.",
        "",
    ])
    return "\n".join(rows)
