"""Deterministic, compact research entry points for external analysis."""

import json
import re
from collections.abc import Mapping
from hashlib import sha256
from importlib import resources
from urllib.parse import urlsplit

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
    successful = sum(page.fetch_status == "success" for page in structures)
    terms = sorted(
        corpus.term_statistics,
        key=lambda item: (
            -item.collection_frequency, -item.document_frequency,
            item.language, item.representation, item.term,
        ),
    )
    ngrams = sorted(
        corpus.ngram_statistics,
        key=lambda item: (
            -item.occurrence_count, -item.document_frequency,
            item.language, item.representation, item.n, item.term,
        ),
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
        "keyphrase_candidate_count": len(keyphrases),
        "top_terms": {
            "sort": ["collection_frequency:desc", "document_frequency:desc", "language:asc", "term:asc"],
            "sort_method": ["collection_frequency:desc", "document_frequency:desc", "language:asc", "representation:asc", "term:asc"],
            "total_count": len(terms),
            "shown_count": min(len(terms), summary_limit),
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
            terms, summary_limit, "corpus.json:term_statistics",
            ["collection_frequency:desc", "document_frequency:desc", "term:asc"],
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
            "total_count": len(ngrams),
            "shown_count": min(len(ngrams), summary_limit),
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
            ngrams, summary_limit, "corpus.json:ngram_statistics",
            ["occurrence_count:desc", "document_frequency:desc", "n:asc", "term:asc"],
            lambda item: {
                "representation": item.representation,
                "n": item.n,
                "term": item.term,
                "occurrence_count": item.occurrence_count,
                "document_frequency": item.document_frequency,
            },
        ),
        "top_terms_by_corpus": _top_terms_by_corpus(corpus, summary_limit),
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
        "cooccurrence_count": len(corpus.cooccurrences),
        "corpus_definition_count": len(corpus.corpus_definitions),
        "scoped_term_count": len(corpus.scoped_term_statistics),
        "keyness_count": len(corpus.keyness),
        "query_relevance_count": len(corpus.query_relevance),
        "fact_candidate_count": sum(len(page.candidates) for page in facts),
        "keyphrase_candidate_count": len(keyphrases),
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
                ("research/evidence/commercial.jsonl", "JSONL", "one observed commercial evidence item", "page_id + source_id", ("candidate_id",), "Raw price/currency/quantity/numeric candidate references", "Evidence only; values are not normalized or verified."),
                ("research/evidence/authorship.jsonl", "JSONL", "one authorship-related metadata or structured-data observation", "page_id + source_id", ("source_artifact",), "Observed author metadata and raw structured data", "Presence does not verify authorship."),
                ("research/evidence/geo-aeo.jsonl", "JSONL", "one GEO/AEO-related structured-data observation", "page_id + source_id", ("source_artifact",), "Observed FAQ/Q&A/HowTo structured data", "Hreflang is represented separately as international SEO metadata; no quality score is inferred."),
                ("research/evidence/international-seo.jsonl", "JSONL", "one international SEO observation", "page_id + source_id", ("source_artifact",), "Observed hreflang metadata", "Hreflang is not evidence of generative-search optimization."),
                ("sections.jsonl", "JSONL", "one heading section or optional unheaded section", "section_id", ("page_id", "fragment_id"), "Heading order and text offsets into pages.full_text", "A null section order identifies unheaded content."),
                ("fragments.jsonl", "JSONL", "one structural or atomic text fragment", "fragment_id", ("page_id", "section_id", "child_fragment_ids"), "Canonical source spans with atomic/container roles", "Only atomic fragments form the non-overlapping text cover; structural containers may overlap descendants."),
                ("language.jsonl", "JSONL", "one page", "page_id", ("section_id", "fragment_id", "query_id", "occurrence_id"), "Local language/lexical analysis with normalized-section and canonical document spans", "Token section offsets remain normalized-local; document offsets are Unicode code points. Chinese/Japanese/Korean/Thai use dedicated local segmenters; other unspaced scripts may use a labeled grapheme fallback. Lemmatization depends on Simplemma coverage."),
                ("facts.jsonl", "JSONL", "one candidate", "page_id + candidate.order", ("section_heading_order",), "Conservative surface/date patterns", "Candidates are not verified claims."),
                ("corpus.json", "JSON", "one corpus aggregate", "page_ids", ("page_id",), "Frequency, TF-IDF, BM25, PMI, scoped corpora and overlap", "Scoped term records identify language/surface and zone/page membership; Full Keyness rows are in statistics/keyness.jsonl."),
                ("statistics/keyness.jsonl", "JSONL", "one page-term comparison", "page_id + term", ("language",), "Log-likelihood against rest of analyzed corpus", "Not a comparison with the language or web at large."),
                ("statistics/overlaps.jsonl", "JSONL", "one exact duplicate group or fuzzy candidate pair", "content_hash or fragment_ids", ("page_id", "fragment_id"), "Exact SHA-256 and RapidFuzz ratio candidate matches", "Fuzzy rows use shingle candidate generation; similarity is not semantic equivalence."),
                ("research/keyphrases.jsonl", "JSONL", "one YAKE phrase candidate", "candidate_id", ("page_id", "section_id", "occurrence_ids"), "YAKE on boundary-separated surface-token segments", "Lower scores rank higher; candidates are heuristic and require linked exact KWIC occurrences."),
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
    evidence = _evidence_views(structures, facts)
    return {
        "research/overview.md": overview,
        "research/summary.json": summary,
        "research/competitors.jsonl": competitor_rows,
        "research/corpus_summary.json": corpus_summary,
        "research/data_index.json": data_index,
        "research/keyphrases.jsonl": keyphrases,
        "research/keyphrase_status.jsonl": keyphrase_statuses,
        "research/evidence/commercial.jsonl": evidence["commercial"],
        "research/evidence/authorship.jsonl": evidence["authorship"],
        "research/evidence/geo-aeo.jsonl": evidence["geo-aeo"],
        "research/evidence/international-seo.jsonl": evidence["international-seo"],
        **_page_markdown_artifacts(structures, documents_by_id, languages_by_id),
    }


def _evidence_views(structures, facts):
    fact_rows = {page.page_id: page for page in facts}
    evidence = {"commercial": [], "authorship": [], "geo-aeo": [], "international-seo": []}
    commercial_kinds = {"numeric", "price", "currency", "quantity"}
    geo_types = {"FAQPage", "QAPage", "HowTo"}
    commercial_types = {"Product", "Offer", "Service", "Review", "AggregateRating", "LocalBusiness"}
    for page in structures:
        for candidate in fact_rows[page.page_id].candidates:
            if candidate.kind in commercial_kinds:
                evidence["commercial"].append({
                    "page_id": page.page_id,
                    "source_id": candidate.candidate_id or f"{page.page_id}:candidate:{candidate.order}",
                    "source_artifact": "facts.jsonl",
                    "kind": candidate.kind,
                    "raw_value": candidate.text,
                    "context": candidate.context,
                    "section_id": candidate.section_id,
                    "fragment_id": candidate.fragment_id,
                })
        for item in page.metadata:
            if item.name in {"author", "article:author", "og:article:author"}:
                evidence["authorship"].append({
                    "page_id": page.page_id,
                    "source_id": f"{page.page_id}:metadata:{item.order}",
                    "source_artifact": "structure.jsonl:metadata",
                    "source": item.source,
                    "raw_value": item.value,
                })
            if item.name == "hreflang":
                evidence["international-seo"].append({
                    "page_id": page.page_id,
                    "source_id": f"{page.page_id}:metadata:{item.order}",
                    "source_artifact": "structure.jsonl:metadata",
                    "source": item.source,
                    "raw_value": item.value,
                    "resolved_value": item.resolved_value,
                })
        for control in page.controls:
            evidence["commercial"].append({
                "page_id": page.page_id,
                "source_id": control.control_id or f"{page.page_id}:control:{len(evidence['commercial'])}",
                "source_artifact": "structure.jsonl:controls",
                "extraction_method": "canonical_control_observation",
                "observation_type": "form_or_button",
                "tag": control.tag,
                "labels": control.labels,
                "fragment_id": None,
            })
        for link in page.links:
            if link.link_type in {"email", "phone", "tel"} or link.href.startswith(("mailto:", "tel:")):
                evidence["commercial"].append({
                    "page_id": page.page_id,
                    "source_id": link.link_id or f"{page.page_id}:link:{len(evidence['commercial'])}",
                    "source_artifact": "structure.jsonl:links",
                    "extraction_method": "canonical_link_observation",
                    "observation_type": "contact_link",
                    "raw_value": link.href,
                    "fragment_id": link.fragment_id,
                    "section_id": link.section_id,
                })
        for table in page.tables:
            evidence["commercial"].append({
                "page_id": page.page_id,
                "source_id": table.table_id,
                "source_artifact": "structure.jsonl:tables",
                "extraction_method": "canonical_table_observation",
                "observation_type": "table_candidate",
                "fragment_ids": table.fragment_ids,
                "section_id": table.section_id,
            })
        for item in page.structured_data:
            types = _structured_types(item.data)
            if types.intersection({"Person", "Organization"}) or _contains_key(item.data, "author"):
                evidence["authorship"].append({
                    "page_id": page.page_id,
                    "source_id": f"{page.page_id}:structured:{item.order}",
                    "source_artifact": "structure.jsonl:structured_data",
                    "format": item.format,
                    "types": tuple(sorted(types)),
                    "raw_value": item.data,
                })
            if types.intersection(commercial_types):
                evidence["commercial"].append({
                    "page_id": page.page_id,
                    "source_id": f"{page.page_id}:structured:{item.order}",
                    "source_artifact": "structure.jsonl:structured_data",
                    "extraction_method": item.format,
                    "observation_type": "commercial_schema",
                    "types": tuple(sorted(types.intersection(commercial_types))),
                    "raw_value": item.data,
                })
            if types.intersection(geo_types) or _contains_key(item.data, "speakable"):
                evidence["geo-aeo"].append({
                    "page_id": page.page_id,
                    "source_id": f"{page.page_id}:structured:{item.order}",
                    "source_artifact": "structure.jsonl:structured_data",
                    "format": item.format,
                    "types": tuple(sorted(types)),
                    "raw_value": item.data,
                })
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

        structured = [
            "---",
            f"page_id: {json.dumps(page.page_id, ensure_ascii=False)}",
            f"url: {json.dumps(page.url, ensure_ascii=False)}",
            f"language: {json.dumps(language.language_code, ensure_ascii=False)}",
            "---",
            "",
        ]
        if page.title:
            structured.extend((f"# {page.title}", ""))
        if page.meta_description:
            structured.extend((f"Meta Description: {page.meta_description}", ""))
        for section in sorted(document.sections, key=lambda item: (item.char_start, item.order or -1)):
            if section.heading:
                structured.extend(("#" * max(1, section.heading_level) + f" {section.heading}", ""))
            fragments = sorted(
                (fragment for fragment in document.fragments
                 if fragment.section_id == section.section_id and fragment.is_atomic),
                key=lambda fragment: (fragment.char_start, fragment.order),
            )
            for fragment in fragments:
                if fragment.dom_tag.lower() in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                    continue
                if not fragment.text.strip():
                    continue
                structured.append(f"<!-- section_id={section.section_id} fragment_id={fragment.fragment_id} -->")
                structured.append(fragment.text.strip())
                structured.append("")
        structured_filename = sha256(page.page_id.encode("utf-8")).hexdigest()[:16] + ".md"
        artifacts[f"research/structured_pages/{structured_filename}"] = "\n".join(structured).rstrip() + "\n"
    return artifacts


def _top_by_language(items, limit, full_data_reference, sort_method, serialize):
    groups = {}
    for item in items:
        groups.setdefault(item.language, []).append(item)
    return {
        language: {
            "sort_method": sort_method,
            "total_count": len(rows),
            "shown_count": min(len(rows), limit),
            "full_data_reference": full_data_reference,
            "language": language,
            "corpus_id": None,
            "aggregation_scope": "language_group",
            "content_scope": "all_extracted_content",
            "items": [serialize(item) for item in rows[:limit]],
        }
        for language, rows in sorted(groups.items())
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
        "top_per_segment": limit,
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
            unlinked_phrases = []
            scoped_phrases = []
            for scope, section_id, selected_tokens in scopes:
                segments = {}
                for token in selected_tokens:
                    segments.setdefault(
                        (token.section_order, token.block_order, token.sentence_order), []
                    ).append(token)
                # Run YAKE once over the full scope. Sentence punctuation remains
                # between tokenized segments to prevent synthetic cross-boundary phrases.
                scope_text = ". ".join(
                    " ".join(token.form for token in segment)
                    for segment in segments.values()
                )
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
                        "reason": "no_exact_surface_occurrence",
                    })
                    continue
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
    terms_by_corpus = {}
    for item in corpus.scoped_term_statistics:
        key = (item.scope, item.key, item.token_representation)
        terms_by_corpus.setdefault(key, []).append(item)
    definitions = {
        (item.scope, item.key, item.token_representation): item
        for item in corpus.corpus_definitions
    }
    results = []
    for key in sorted(definitions):
        rows = sorted(
            terms_by_corpus.get(key, ()),
            key=lambda item: (-item.frequency, -item.document_frequency, item.term),
        )
        definition = definitions[key]
        results.append({
            "scope": definition.scope,
            "key": definition.key,
            "token_representation": definition.token_representation,
            "page_ids": definition.page_ids,
            "page_count": len(definition.page_ids),
            "token_count": definition.token_count,
            "total_term_count": len(rows),
            "shown_count": min(len(rows), limit),
            "sort_method": ["frequency:desc", "document_frequency:desc", "term:asc"],
            "full_data_reference": "corpus.json:scoped_term_statistics",
            "items": [
                {
                    "term": item.term,
                    "frequency": item.frequency,
                    "document_frequency": item.document_frequency,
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
