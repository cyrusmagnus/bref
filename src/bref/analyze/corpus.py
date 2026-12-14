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


@dataclass(frozen=True)
class NgramStatistics:
    language: str
    n: int
    term: str
    occurrence_count: int
    document_frequency: int
    page_ids: tuple[str, ...]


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


@dataclass(frozen=True)
class ContentOverlap:
    language: str
    page_ids: tuple[str, str]
    shared_terms: tuple[str, ...]
    jaccard: float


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
    )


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

        for term, frequency in collection_frequency.items():
            df = document_frequency[term]
            idf = math.log((doc_count + 1) / (df + 1)) + 1
            page_frequencies = tuple(
                (page.page_id, terms[term]) for page, terms, _ in docs if terms[term]
            )
            tf_idf = tuple(
                (page.page_id, terms[term] / length * idf)
                for page, terms, length in docs
                if terms[term] and length
            )
            term_statistics.append(
                TermStatistics(language, term, frequency, df, idf, page_frequencies, tf_idf)
            )

        ngrams_by_key: dict[tuple[int, str], list[tuple[str, int]]] = {}
        for page, _, _ in docs:
            page_ngrams: Counter[tuple[int, str]] = Counter()
            for ngram in page.ngram_frequencies or ():
                page_ngrams[(ngram.n, ngram.term)] += ngram.count
            for key, count in page_ngrams.items():
                ngrams_by_key.setdefault(key, []).append((page.page_id, count))
        ngram_statistics.extend(
            NgramStatistics(
                language, n, term, sum(count for _, count in page_counts),
                len(page_counts), tuple(page_id for page_id, _ in page_counts),
            )
            for (n, term), page_counts in ngrams_by_key.items()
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
        left_marginals: Counter[str] = Counter()
        right_marginals: Counter[str] = Counter()
        total_pairs = 0
        page_term_sets = []
        for page, _, _ in docs:
            sections: dict[tuple[int | None, int, int], list[TokenOccurrence]] = {}
            for token in page.tokens or ():
                sections.setdefault(
                    (token.section_order, token.block_order, token.sentence_order), []
                ).append(token)
            page_pairs: set[tuple[str, str]] = set()
            for section_tokens in sections.values():
                lemmas = [(token.lemma or token.form).casefold() for token in section_tokens]
                for left, right in pairwise(lemmas):
                    pair = (left, right)
                    bigram_counts[pair] += 1
                    left_marginals[left] += 1
                    right_marginals[right] += 1
                    page_pairs.add(pair)
                    total_pairs += 1
            for pair in page_pairs:
                bigram_pages.setdefault(pair, []).append(page.page_id)
            term_order = tuple(
                dict.fromkeys((token.lemma or token.form).casefold() for token in page.tokens or ())
            )
            page_term_sets.append((page.page_id, set(terms), term_order))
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
                )
            )

        for index, (first_id, first_terms, first_order) in enumerate(page_term_sets):
            for second_id, second_terms, _ in page_term_sets[index + 1 :]:
                shared = tuple(term for term in first_order if term in second_terms)
                if shared:
                    content_overlaps.append(
                        ContentOverlap(
                            language, (first_id, second_id), shared,
                            len(shared) / len(first_terms | second_terms),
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
