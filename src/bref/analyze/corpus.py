"""Aggregate source-linked, dependency-free corpus observations."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from urllib.parse import urlsplit

from bref.analyze.facts import FactsPage
from bref.analyze.language import LanguagePage, TokenOccurrence
from bref.analyze.structure import StructurePage
from bref.fetch.input import SerpSource


@dataclass(frozen=True)
class QueryCoverage:
    cluster_id: str
    query: str
    geo: str | None
    language: str | None
    source_page_ids: tuple[str, ...]
    available_page_ids: tuple[str, ...]
    matched_page_ids: tuple[str, ...]
    occurrence_count: int


@dataclass(frozen=True)
class FormatCoverage:
    kind: str
    observed_page_count: int
    total_block_count: int
    page_ids: tuple[str, ...]


@dataclass(frozen=True)
class CandidateRecurrence:
    kind: str
    text: str
    page_ids: tuple[str, ...]
    occurrence_count: int
    method: str = "exact_surface_match"


@dataclass(frozen=True)
class TermStatistics:
    language: str
    term: str
    collection_frequency: int
    document_frequency: int
    idf: float
    page_frequencies: tuple[tuple[str, int], ...]
    tf_idf: tuple[tuple[str, float], ...]
    representation: str = "lemma_or_surface_fallback"


@dataclass(frozen=True)
class NgramStatistics:
    language: str
    n: int
    term: str
    occurrence_count: int
    document_frequency: int
    page_ids: tuple[str, ...]
    representation: str = "surface"


@dataclass(frozen=True)
class QueryRelevance:
    cluster_id: str
    query: str
    geo: str | None
    language: str | None
    page_id: str
    tf_idf_score: float
    bm25_score: float
    query_terms: tuple[str, ...]
    bm25_parameters: tuple[tuple[str, float], ...] = (("k1", 1.5), ("b", 0.75))
    match_scope: str = "serp_provenance"
    representation: str = "lemma_or_surface_fallback"


@dataclass(frozen=True)
class CollocationOccurrence:
    page_id: str
    section_id: str | None
    left_token_id: str
    right_token_id: str
    left_document_char_start: int | None
    left_document_char_end: int | None
    right_document_char_start: int | None
    right_document_char_end: int | None


@dataclass(frozen=True)
class Cooccurrence:
    language: str
    scope: str
    window_size: int
    left_term: str
    right_term: str
    frequency: int
    page_counts: tuple[tuple[str, int], ...]
    section_ids: tuple[str, ...]
    method: str = "ordered_token_window"
    representation: str = "lemma_or_surface_fallback"


@dataclass(frozen=True)
class Collocation:
    language: str
    left: str
    right: str
    occurrence_count: int
    pmi: float
    page_ids: tuple[str, ...]
    document_frequency: int = 0
    domain_frequency: int = 0
    log_likelihood: float = 0.0
    dice: float = 0.0
    scope: str = "adjacent_within_sentence_and_block"
    occurrences: tuple[CollocationOccurrence, ...] = ()
    representation: str = "lemma_or_surface_fallback"


@dataclass(frozen=True)
class Keyness:
    page_id: str
    language: str
    term: str
    log_likelihood: float
    direction: str
    term_frequency_in_document: int = 0
    term_frequency_in_reference: int = 0
    document_token_count: int = 0
    reference_token_count: int = 0
    document_per_thousand: float = 0.0
    reference_per_thousand: float = 0.0
    reference_corpus_id: str = "document_vs_remaining_language_corpus"
    representation: str = "lemma_or_surface_fallback"


@dataclass(frozen=True)
class ContentOverlap:
    language: str
    page_ids: tuple[str, str]
    shared_terms: tuple[str, ...]
    jaccard: float
    representation: str = "lemma_or_surface_fallback"


@dataclass(frozen=True)
class SectionRelevance:
    page_id: str
    section_id: str | None
    heading_order: int | None
    cluster_id: str
    query: str
    geo: str | None
    language: str | None
    query_terms: tuple[str, ...]
    query_term_count: int
    bm25_score: float
    score_method: str = "section_bm25(k1=1.5,b=0.75,language_corpus_idf)"


@dataclass(frozen=True)
class CorpusDefinition:
    scope: str
    key: str
    token_representation: str
    page_ids: tuple[str, ...]
    token_count: int


@dataclass(frozen=True)
class ScopedTermStatistics:
    scope: str
    key: str
    token_representation: str
    term: str
    frequency: int
    document_frequency: int
    page_ids: tuple[str, ...]


@dataclass(frozen=True)
class DescriptivePageMetrics:
    page_id: str
    character_count: int | None
    paragraph_count: int | None
    token_count: int | None
    unique_token_count: int | None
    lexical_diversity: float | None
    heading_count: int
    link_count: int
    table_count: int
    table_row_count: int
    table_cell_count: int
    list_count: int
    list_item_count: int
    media_count: int
    control_count: int
    quote_candidate_count: int


@dataclass(frozen=True)
class CorpusAnalysis:
    page_ids: tuple[str, ...]
    analysis_status: str
    structure_available_page_ids: tuple[str, ...]
    fact_available_page_ids: tuple[str, ...]
    language_declarations: tuple[tuple[str, int], ...]
    format_coverage: tuple[FormatCoverage, ...]
    query_coverage: tuple[QueryCoverage, ...]
    candidate_recurrence: tuple[CandidateRecurrence, ...]
    operation_statuses: tuple[tuple[str, str], ...]
    term_statistics: tuple[TermStatistics, ...] = ()
    ngram_statistics: tuple[NgramStatistics, ...] = ()
    query_relevance: tuple[QueryRelevance, ...] = ()
    collocations: tuple[Collocation, ...] = ()
    keyness: tuple[Keyness, ...] = ()
    content_overlaps: tuple[ContentOverlap, ...] = ()
    corpus_definitions: tuple[CorpusDefinition, ...] = ()
    scoped_term_statistics: tuple[ScopedTermStatistics, ...] = ()
    descriptive_page_metrics: tuple[DescriptivePageMetrics, ...] = ()
    section_relevance: tuple[SectionRelevance, ...] = ()
    cooccurrences: tuple[Cooccurrence, ...] = ()


def analyze_corpus(
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage],
    facts: Sequence[FactsPage],
) -> CorpusAnalysis:
    """Aggregate only observations that upstream modules actually produced."""
    _validate_pages(structures, languages, facts)

    page_ids = tuple(page.page_id for page in structures)
    structure_available = tuple(
        page.page_id
        for page in structures
        if page.fetch_status == "success" and page.ingest_error is None
    )
    fact_available = tuple(
        page.page_id
        for page in facts
        if page.fetch_status == "success" and page.ingest_error is None
    )

    language_counts = Counter(
        page.declared_language
        for page in languages
        if page.declared_language is not None
    )
    format_coverage = _format_coverage(structures, structure_available)
    query_coverage = _query_coverage(languages)
    candidate_recurrence = _candidate_recurrence(facts, fact_available)
    lexical = _lexical_aggregates(languages)
    corpus_definitions, scoped_term_statistics = _scoped_corpora(languages)
    descriptive_metrics = _descriptive_metrics(structures, languages, facts)
    section_relevance = _section_relevance(languages)
    cooccurrences = _cooccurrences(languages)
    lexical_status = _lexical_status(languages)

    statuses = (
        (
            "format_prevalence",
            _status(structure_available, page_ids)
            if not any(page.extraction_errors for page in structures)
            else "partial",
        ),
        ("query_surface_coverage", _query_status(query_coverage)),
        (
            "exact_fact_candidate_recurrence",
            _status(fact_available, page_ids)
            if not any(page.extraction_errors for page in facts)
            else "partial",
        ),
        ("lexical_statistics", lexical_status),
        ("corpus_definitions", _result_status(languages, corpus_definitions)),
        ("scoped_term_statistics", _result_status(languages, scoped_term_statistics)),
        ("section_relevance", _result_status(languages, section_relevance)),
        ("cooccurrences", _result_status(languages, cooccurrences)),
        ("collocations", lexical_status),
        ("keyness", lexical_status),
        ("query_relevance", lexical_status),
        ("content_overlap", lexical_status),
    )
    overall_status = (
        "computed"
        if all(status in {"computed", "not_applicable"} for _, status in statuses)
        else "partial"
    )
    return CorpusAnalysis(
        page_ids=page_ids,
        analysis_status=overall_status,
        structure_available_page_ids=structure_available,
        fact_available_page_ids=fact_available,
        language_declarations=tuple(sorted(language_counts.items())),
        format_coverage=format_coverage,
        query_coverage=query_coverage,
        candidate_recurrence=candidate_recurrence,
        operation_statuses=statuses,
        term_statistics=lexical[0],
        ngram_statistics=lexical[1],
        query_relevance=lexical[2],
        collocations=lexical[3],
        keyness=lexical[4],
        content_overlaps=lexical[5],
        corpus_definitions=corpus_definitions,
        scoped_term_statistics=scoped_term_statistics,
        descriptive_page_metrics=descriptive_metrics,
        section_relevance=section_relevance,
        cooccurrences=cooccurrences,
    )


def _section_relevance(languages: Sequence[LanguagePage]):
    sections_by_page = {}
    document_frequency: dict[str, Counter[str]] = {}
    section_lengths: Counter[str] = Counter()
    section_counts: Counter[str] = Counter()
    for page in languages:
        if page.tokens is None:
            continue
        grouped: dict[int | None, list[TokenOccurrence]] = {}
        for token in page.tokens:
            grouped.setdefault(token.section_order, []).append(token)
        language = page.language_code or "undetermined"
        page_sections = []
        for heading_order, tokens in grouped.items():
            terms = Counter((token.lemma or token.form).casefold() for token in tokens)
            page_sections.append((heading_order, tokens[0].section_id, terms, len(tokens)))
            section_counts[language] += 1
            section_lengths[language] += len(tokens)
            document_frequency.setdefault(language, Counter()).update(terms.keys())
        sections_by_page[page.page_id] = (language, page_sections)

    results = []
    for page in languages:
        scoped = sections_by_page.get(page.page_id)
        if scoped is None:
            continue
        language, sections = scoped
        total_sections = section_counts[language]
        average_length = section_lengths[language] / total_sections if total_sections else 0
        seen_sources = set()
        for match in page.token_query_matches or ():
            source = match.source
            source_key = (source.cluster_id, source.query, source.geo, source.language)
            if source_key in seen_sources:
                continue
            seen_sources.add(source_key)
            query_terms = tuple(dict.fromkeys(term.casefold() for term in match.query_terms))
            if not query_terms:
                continue
            frequencies = Counter(term.casefold() for term in match.query_terms)
            for heading_order, section_id, terms, length in sections:
                score = 0.0
                for term, query_frequency in frequencies.items():
                    tf = terms[term]
                    df = document_frequency[language][term]
                    idf = math.log(1 + (total_sections - df + 0.5) / (df + 0.5))
                    denominator = tf + 1.5 * (1 - 0.75 + 0.75 * length / average_length)
                    if tf and denominator and average_length:
                        score += idf * tf * 2.5 / denominator * query_frequency
                results.append(SectionRelevance(
                    page.page_id,
                    section_id,
                    heading_order,
                    source.cluster_id,
                    source.query,
                    source.geo,
                    source.language,
                    query_terms,
                    sum(terms[term] for term in frequencies),
                    score,
                ))
    return tuple(results)


def _cooccurrences(languages: Sequence[LanguagePage]):
    frequencies: Counter[tuple[str, str, int, str, str]] = Counter()
    page_counts: dict[tuple[str, str, int, str, str], Counter[str]] = {}
    section_ids: dict[tuple[str, str, int, str, str], set[str]] = {}
    for page in languages:
        if page.tokens is None:
            continue
        language = page.language_code or "undetermined"
        units: dict[tuple[str, int | None, int | None, int | None], list[TokenOccurrence]] = {}
        for token in page.tokens:
            for scope, section_order, block_order, sentence_order in (
                ("sentence", token.section_order, token.block_order, token.sentence_order),
                ("paragraph", token.section_order, token.block_order, None),
                ("section", token.section_order, None, None),
                ("document", None, None, None),
            ):
                units.setdefault((scope, section_order, block_order, sentence_order), []).append(token)
        for (scope, _, _, _), tokens in units.items():
            tokens.sort(key=lambda token: token.order)
            terms = [(token.lemma or token.form).casefold() for token in tokens]
            if scope == "sentence" or scope == "paragraph":
                for left_index, left in enumerate(terms):
                    for window in (1, 2, 5, 10):
                        for right_index in range(left_index + 1, min(len(terms), left_index + window + 1)):
                            right = terms[right_index]
                            key = (language, "block" if scope == "paragraph" else scope, window, left, right)
                            frequencies[key] += 1
                            page_counts.setdefault(key, Counter())[page.page_id] += 1
                            for token in (tokens[left_index], tokens[right_index]):
                                if token.section_id is not None:
                                    section_ids.setdefault(key, set()).add(token.section_id)
            else:
                unique = tuple(dict.fromkeys(terms))
                for left_index, left in enumerate(unique):
                    for right in unique[left_index + 1:]:
                        key = (language, scope, 0, left, right)
                        frequencies[key] += 1
                        page_counts.setdefault(key, Counter())[page.page_id] += 1
                        for token in tokens:
                            if token.section_id is not None:
                                section_ids.setdefault(key, set()).add(token.section_id)
    results = []
    for key in sorted(frequencies):
        language, scope, window, left, right = key
        pages = page_counts[key]
        results.append(Cooccurrence(
            language,
            scope,
            window,
            left,
            right,
            frequencies[key],
            tuple(sorted(pages.items())),
            tuple(sorted(section_ids.get(key, ()))),
        ))
    return tuple(results)


def _descriptive_metrics(structures, languages, facts):
    languages_by_id = {page.page_id: page for page in languages}
    facts_by_id = {page.page_id: page for page in facts}
    rows = []
    for structure in structures:
        language = languages_by_id[structure.page_id]
        candidates = facts_by_id[structure.page_id].candidates
        unique_cells = {
            cell.cell_id for table in structure.tables for row in table.rows for cell in row
        }
        rows.append(DescriptivePageMetrics(
            page_id=structure.page_id,
            character_count=language.character_count,
            paragraph_count=language.paragraph_count,
            token_count=language.token_count,
            unique_token_count=language.unique_token_count,
            lexical_diversity=language.lexical_diversity,
            heading_count=sum(1 for _ in _walk_headings(structure.headings)),
            link_count=len(structure.links),
            table_count=len(structure.tables),
            table_row_count=sum(table.row_count for table in structure.tables),
            table_cell_count=len(unique_cells),
            list_count=len(structure.lists),
            list_item_count=sum(len(listing.items) for listing in structure.lists),
            media_count=len(structure.media),
            control_count=len(structure.controls),
            quote_candidate_count=sum(candidate.kind == "quote" for candidate in candidates),
        ))
    return tuple(rows)


def _walk_headings(headings):
    for heading in headings:
        yield heading
        yield from _walk_headings(heading.children)


def _scoped_corpora(languages: Sequence[LanguagePage]):
    page_ids: dict[tuple[str, str, str], set[str]] = {}
    token_totals: Counter[tuple[str, str, str]] = Counter()
    frequencies: Counter[tuple[str, str, str, str]] = Counter()
    term_pages: dict[tuple[str, str, str, str], set[str]] = {}

    for page in languages:
        if page.tokens is None:
            continue
        scopes = {("all", "all")}
        scopes.update(("cluster", source.cluster_id) for source in page.sources)
        scopes.update(("geo", source.geo) for source in page.sources if source.geo)
        scopes.add(("language", page.language_code or "undetermined"))
        zones = {token.zone or "unknown" for token in page.tokens}
        for scope, key in scopes:
            for representation in ("surface", "lemma"):
                page_ids.setdefault((scope, key, representation), set()).add(page.page_id)
        for zone in zones:
            for representation in ("surface", "lemma"):
                page_ids.setdefault(("zone", zone, representation), set()).add(page.page_id)

        for token in page.tokens:
            token_scopes = scopes | {("zone", token.zone or "unknown")}
            values = {
                "surface": token.form.casefold(),
                "lemma": token.lemma.casefold() if token.lemma else None,
            }
            for scope, key in token_scopes:
                for representation, term in values.items():
                    if term is None:
                        continue
                    corpus_key = (scope, key, representation)
                    term_key = (*corpus_key, term)
                    frequencies[term_key] += 1
                    token_totals[corpus_key] += 1
                    term_pages.setdefault(term_key, set()).add(page.page_id)

    page_order = {page.page_id: order for order, page in enumerate(languages)}
    definitions = tuple(
        CorpusDefinition(
            scope,
            key,
            representation,
            tuple(sorted(members, key=page_order.__getitem__)),
            token_totals[(scope, key, representation)],
        )
        for (scope, key, representation), members in sorted(page_ids.items())
    )
    statistics = tuple(
        ScopedTermStatistics(
            scope,
            key,
            representation,
            term,
            frequency,
            len(term_pages[(scope, key, representation, term)]),
            tuple(sorted(term_pages[(scope, key, representation, term)], key=page_order.__getitem__)),
        )
        for (scope, key, representation, term), frequency in sorted(frequencies.items())
    )
    return definitions, statistics


def _validate_pages(
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage],
    facts: Sequence[FactsPage],
) -> None:
    page_id_sequences = tuple(
        tuple(page.page_id for page in pages) for pages in (structures, languages, facts)
    )
    if any(len(set(page_ids)) != len(page_ids) for page_ids in page_id_sequences):
        raise ValueError("Analysis pages must have unique page IDs.")
    if not page_id_sequences[0] == page_id_sequences[1] == page_id_sequences[2]:
        raise ValueError("Structure, language, and facts must have the same page IDs in the same order.")


def _format_coverage(
    structures: Sequence[StructurePage], available_page_ids: tuple[str, ...]
) -> tuple[FormatCoverage, ...]:
    available = set(available_page_ids)
    page_counts: dict[str, list[str]] = {}
    total_counts: Counter[str] = Counter()
    for page in structures:
        if page.page_id not in available:
            continue
        for kind, count in page.block_counts:
            if count <= 0:
                continue
            page_counts.setdefault(kind, []).append(page.page_id)
            total_counts[kind] += count
    return tuple(
        FormatCoverage(kind, len(page_counts[kind]), total_counts[kind], tuple(page_counts[kind]))
        for kind in sorted(page_counts)
    )


def _query_coverage(languages: Sequence[LanguagePage]) -> tuple[QueryCoverage, ...]:
    source_pages: dict[tuple[str, str, str | None, str | None], list[str]] = {}
    available_pages: dict[tuple[str, str, str | None, str | None], list[str]] = {}
    matched_pages: dict[tuple[str, str, str | None, str | None], list[str]] = {}
    occurrence_counts: Counter[tuple[str, str, str | None, str | None]] = Counter()
    source_examples: dict[tuple[str, str, str | None, str | None], SerpSource] = {}

    for page in languages:
        sources_by_key: dict[tuple[str, str, str | None, str | None], SerpSource] = {}
        for source in page.sources:
            sources_by_key.setdefault(_query_key(source), source)
        matches_by_key: dict[tuple[str, str, str | None, str | None], int] = {}
        if page.query_matches is not None:
            for match in page.query_matches:
                key = _query_key(match.source)
                matches_by_key.setdefault(key, match.occurrence_count)
        for key, source in sources_by_key.items():
            source_examples.setdefault(key, source)
            source_pages.setdefault(key, []).append(page.page_id)
            if page.query_matches is None:
                continue
            available_pages.setdefault(key, []).append(page.page_id)
            occurrences = matches_by_key.get(key, 0)
            if occurrences:
                matched_pages.setdefault(key, []).append(page.page_id)
                occurrence_counts[key] += occurrences

    return tuple(
        QueryCoverage(
            cluster_id=source.cluster_id,
            query=source.query,
            geo=source.geo,
            language=source.language,
            source_page_ids=tuple(source_pages[key]),
            available_page_ids=tuple(available_pages.get(key, ())),
            matched_page_ids=tuple(matched_pages.get(key, ())),
            occurrence_count=occurrence_counts[key],
        )
        for key, source in source_examples.items()
    )


def _candidate_recurrence(
    facts: Sequence[FactsPage], available_page_ids: tuple[str, ...]
) -> tuple[CandidateRecurrence, ...]:
    available = set(available_page_ids)
    page_ids: dict[tuple[str, str], list[str]] = {}
    occurrence_counts: Counter[tuple[str, str]] = Counter()
    for page in facts:
        if page.page_id not in available:
            continue
        for candidate in page.candidates:
            key = (candidate.kind, candidate.text)
            occurrence_counts[key] += 1
            pages = page_ids.setdefault(key, [])
            if not pages or pages[-1] != page.page_id:
                pages.append(page.page_id)
    return tuple(
        CandidateRecurrence(kind, text, tuple(ids), occurrence_counts[(kind, text)])
        for (kind, text), ids in page_ids.items()
    )


def _lexical_status(languages: Sequence[LanguagePage]) -> str:
    eligible = tuple(
        page for page in languages
        if page.fetch_status == "success" and page.ingest_error is None
    )
    if not eligible:
        return "not_applicable"
    available = sum(page.tokens is not None for page in eligible)
    if available == 0:
        return "unavailable"
    return "computed" if available == len(eligible) else "partial"


def _lexical_aggregates(languages: Sequence[LanguagePage]):
    documents: dict[str, list[tuple[LanguagePage, Counter[str], int]]] = {}
    for page in languages:
        if page.tokens is None:
            continue
        terms = Counter((token.lemma or token.form).casefold() for token in page.tokens)
        documents.setdefault(page.language_code or "undetermined", []).append(
            (page, terms, len(page.tokens))
        )

    term_statistics = []
    ngram_statistics = []
    query_relevance = []
    collocations = []
    keyness = []
    content_overlaps = []
    for language, docs in documents.items():
        doc_count = len(docs)
        total_tokens = sum(length for _, _, length in docs)
        average_length = total_tokens / doc_count if doc_count else 0
        document_frequency = Counter(
            term for _, terms, _ in docs for term in terms
        )
        collection_frequency: Counter[str] = Counter()
        for _, terms, _ in docs:
            collection_frequency.update(terms)

        for representation in ("surface", "lemma"):
            representation_docs = []
            for page, _, _ in docs:
                tokens = page.tokens or ()
                terms = Counter(
                    token.form.casefold() if representation == "surface"
                    else token.lemma.casefold()
                    for token in tokens
                    if representation == "surface" or token.lemma is not None
                )
                if terms:
                    representation_docs.append((page, terms, sum(terms.values())))
            representation_doc_count = len(representation_docs)
            representation_frequency: Counter[str] = Counter()
            representation_df: Counter[str] = Counter()
            for _, terms, _ in representation_docs:
                representation_frequency.update(terms)
                representation_df.update(terms.keys())
            for term, frequency in representation_frequency.items():
                df = representation_df[term]
                idf = math.log((representation_doc_count + 1) / (df + 1)) + 1
                page_frequencies = tuple(
                    (page.page_id, terms[term])
                    for page, terms, _ in representation_docs if terms[term]
                )
                tf_idf = tuple(
                    (page.page_id, terms[term] / length * idf)
                    for page, terms, length in representation_docs
                    if terms[term] and length
                )
                term_statistics.append(TermStatistics(
                    language, term, frequency, df, idf, page_frequencies, tf_idf,
                    representation,
                ))

        ngrams_by_key: dict[tuple[int, str, str], list[tuple[str, int]]] = {}
        for page, _, _ in docs:
            page_ngrams: Counter[tuple[int, str, str]] = Counter()
            for ngram in page.ngram_frequencies or ():
                page_ngrams[(ngram.n, ngram.term, ngram.representation)] += ngram.count
            for key, count in page_ngrams.items():
                ngrams_by_key.setdefault(key, []).append((page.page_id, count))
        ngram_statistics.extend(
            NgramStatistics(
                language, n, term, sum(count for _, count in page_counts),
                len(page_counts), tuple(page_id for page_id, _ in page_counts), representation,
            )
            for (n, term, representation), page_counts in ngrams_by_key.items()
        )

        for page, terms, length in docs:
            for match in page.token_query_matches or ():
                query_counts = Counter(match.query_terms)
                tf_idf_score = 0.0
                bm25_score = 0.0
                for term, query_frequency in query_counts.items():
                    tf = terms[term]
                    df = document_frequency[term]
                    idf = math.log((doc_count + 1) / (df + 1)) + 1
                    tf_idf_score += tf / length * idf * query_frequency if length else 0.0
                    bm25_idf = math.log(1 + (doc_count - df + 0.5) / (df + 0.5))
                    denominator = tf + 1.5 * (1 - 0.75 + 0.75 * length / average_length)
                    bm25_score += (
                        bm25_idf * tf * 2.5 / denominator * query_frequency
                        if denominator and average_length else 0.0
                    )
                source = match.source
                query_relevance.append(
                    QueryRelevance(
                        source.cluster_id, source.query, source.geo, source.language,
                        page.page_id, tf_idf_score, bm25_score, match.query_terms,
                        match_scope=match.match_scope,
                    )
                )

        for page, terms, length in docs:
            other_total = total_tokens - length
            if not length or not other_total:
                continue
            for term in collection_frequency:
                a = terms[term]
                c = collection_frequency[term] - a
                if not a and not c:
                    continue
                b = length - a
                d = other_total - c
                score = _log_likelihood(a, b, c, d)
                keyness.append(
                    Keyness(
                        page.page_id,
                        language,
                        term,
                        score,
                        "page" if a / length > c / other_total else "corpus",
                        term_frequency_in_document=a,
                        term_frequency_in_reference=c,
                        document_token_count=length,
                        reference_token_count=other_total,
                        document_per_thousand=a * 1000 / length,
                        reference_per_thousand=c * 1000 / other_total,
                    )
                )

        bigram_counts: Counter[tuple[str, str]] = Counter()
        bigram_pages: dict[tuple[str, str], list[str]] = {}
        bigram_occurrences: dict[tuple[str, str], list[CollocationOccurrence]] = {}
        left_marginals: Counter[str] = Counter()
        right_marginals: Counter[str] = Counter()
        total_pairs = 0
        terms_by_page = {page.page_id: terms for page, terms, _ in docs}
        page_term_sets: list[tuple[str, Counter[str]]] = []
        for page, _, _ in docs:
            sections: dict[tuple[int | None, int, int], list[TokenOccurrence]] = {}
            for token in page.tokens or ():
                sections.setdefault(
                    (token.section_order, token.block_order, token.sentence_order), []
                ).append(token)
            page_pairs: set[tuple[str, str]] = set()
            for section_tokens in sections.values():
                lemmas = [(token.lemma or token.form).casefold() for token in section_tokens]
                for (left, left_token), (right, right_token) in pairwise(zip(lemmas, section_tokens)):
                    pair = (left, right)
                    bigram_counts[pair] += 1
                    left_marginals[left] += 1
                    right_marginals[right] += 1
                    page_pairs.add(pair)
                    bigram_occurrences.setdefault(pair, []).append(CollocationOccurrence(
                        page.page_id,
                        left_token.section_id,
                        f"{page.page_id}:lexical-token:{left_token.order}",
                        f"{page.page_id}:lexical-token:{right_token.order}",
                        left_token.document_char_start,
                        left_token.document_char_end,
                        right_token.document_char_start,
                        right_token.document_char_end,
                    ))
                    total_pairs += 1
            for pair in page_pairs:
                bigram_pages.setdefault(pair, []).append(page.page_id)
            page_term_sets.append((page.page_id, terms_by_page[page.page_id]))
        for (left, right), frequency in bigram_counts.items():
            pmi = math.log2(
                frequency * total_pairs
                / (left_marginals[left] * right_marginals[right])
            )
            page_ids = tuple(bigram_pages[(left, right)])
            left_count = left_marginals[left]
            right_count = right_marginals[right]
            collocations.append(
                Collocation(
                    language,
                    left,
                    right,
                    frequency,
                    pmi,
                    page_ids,
                    document_frequency=len(page_ids),
                    domain_frequency=len({
                        urlsplit(page.url).hostname
                        for page, _, _ in docs
                        if page.page_id in page_ids and urlsplit(page.url).hostname
                    }),
                    log_likelihood=_log_likelihood(
                        frequency,
                        left_count - frequency,
                        right_count - frequency,
                        total_pairs - left_count - right_count + frequency,
                    ),
                    dice=2 * frequency / (left_count + right_count),
                    occurrences=tuple(bigram_occurrences[(left, right)]),
                )
            )

        for index, (first_id, first_terms) in enumerate(page_term_sets):
            for second_id, second_terms in page_term_sets[index + 1 :]:
                shared = tuple(term for term in first_terms if term in second_terms)
                if shared:
                    union_count = len(first_terms) + len(second_terms) - len(shared)
                    content_overlaps.append(
                        ContentOverlap(
                            language, (first_id, second_id), shared,
                            len(shared) / union_count,
                        )
                    )

    return (
        tuple(term_statistics), tuple(ngram_statistics), tuple(query_relevance),
        tuple(collocations), tuple(keyness), tuple(content_overlaps),
    )


def _log_likelihood(a: int, b: int, c: int, d: int) -> float:
    total = a + b + c + d
    row_one, row_two = a + b, c + d
    col_one, col_two = a + c, b + d
    score = 0.0
    for observed, expected in (
        (a, row_one * col_one / total),
        (b, row_one * col_two / total),
        (c, row_two * col_one / total),
        (d, row_two * col_two / total),
    ):
        if observed:
            score += observed * math.log(observed / expected)
    return 2 * score


def _query_key(source: SerpSource) -> tuple[str, str, str | None, str | None]:
    return source.cluster_id, source.query, source.geo, source.language


def _result_status(pages, results):
    if not any(page.tokens is not None for page in pages):
        return "unavailable"
    return "computed" if results else "no_observations"


def _status(available: tuple[str, ...], page_ids: tuple[str, ...]) -> str:
    return "computed" if len(available) == len(page_ids) else "partial"


def _query_status(coverage: tuple[QueryCoverage, ...]) -> str:
    if not coverage:
        return "not_applicable"
    return (
        "computed"
        if all(item.source_page_ids == item.available_page_ids for item in coverage)
        else "partial"
    )
