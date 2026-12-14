import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

import simplemma
from lingua import LanguageDetectorBuilder

from bref.analyze.document import CanonicalDocument
from bref.analyze.ingest import IngestedPage
from bref.analyze.structure import StructurePage
from bref.analyze.text import TextFragment, extract_text
from bref.fetch.input import SerpSource


@dataclass(frozen=True)
class SectionMetrics:
    heading_order: int | None
    character_count: int
    paragraph_count: int
    token_count: int | None = None
    unique_token_count: int | None = None
    lexical_diversity: float | None = None


@dataclass(frozen=True)
class QueryOccurrence:
    section_order: int | None
    context: str


@dataclass(frozen=True)
class QueryMatch:
    source: SerpSource
    occurrence_count: int
    occurrences: tuple[QueryOccurrence, ...]
    match_scope: str = "serp_provenance"


@dataclass(frozen=True)
class TokenOccurrence:
    section_order: int | None
    order: int
    form: str
    lemma: str | None
    start: int
    end: int
    sentence_order: int = 0
    block_order: int = 0


@dataclass(frozen=True)
class TermFrequency:
    section_order: int | None
    term: str
    count: int


@dataclass(frozen=True)
class NgramFrequency:
    section_order: int | None
    n: int
    term: str
    count: int


@dataclass(frozen=True)
class TokenQueryMatch:
    source: SerpSource
    token_occurrence_count: int
    lemma_occurrence_count: int
    occurrences: tuple[QueryOccurrence, ...]
    query_terms: tuple[str, ...] = ()
    match_scope: str = "serp_provenance"


@dataclass(frozen=True)
class LanguagePage:
    page_id: str
    url: str
    final_url: str | None
    sources: tuple[SerpSource, ...]
    query_languages: tuple[str, ...]
    declared_language: str | None
    language_code: str | None
    language_status: str
    fetch_status: str
    fetch_attempts: int
    fetch_error: str | None
    ingest_error: str | None
    analysis_status: str
    character_count: int | None
    paragraph_count: int | None
    sections: tuple[SectionMetrics, ...]
    query_matches: tuple[QueryMatch, ...] | None
    operation_statuses: tuple[tuple[str, str], ...] = ()
    language_method: str = "unavailable"
    token_count: int | None = None
    unique_token_count: int | None = None
    lexical_diversity: float | None = None
    tokens: tuple[TokenOccurrence, ...] | None = None
    term_frequencies: tuple[TermFrequency, ...] | None = None
    lemma_frequencies: tuple[TermFrequency, ...] | None = None
    ngram_frequencies: tuple[NgramFrequency, ...] | None = None
    token_query_matches: tuple[TokenQueryMatch, ...] | None = None
    language_confidence: float | None = None
    token_offset_basis: str = "normalized_text_within_section"


_MAX_CONTEXTS_PER_QUERY = 5
_MAX_CONTEXT_LENGTH = 160
def analyze_language(
    pages: Sequence[IngestedPage],
    structures: Sequence[StructurePage],
    documents: Sequence[CanonicalDocument] | None = None,
    research_queries: Sequence[SerpSource] | None = None,
) -> tuple[LanguagePage, ...]:
    structures_by_id = {structure.page_id: structure for structure in structures}
    if len(structures_by_id) != len(structures):
        raise ValueError("Structure pages must have unique page IDs.")
    documents_by_id = {document.page_id: document for document in documents or ()}
    if documents is not None and (
        len(documents_by_id) != len(documents)
        or tuple(documents_by_id) != tuple(page.page_id for page in pages)
    ):
        raise ValueError("Canonical documents must match language pages by unique page ID and order.")

    results = []
    for page in pages:
        structure = structures_by_id.get(page.page_id)
        query_languages = tuple(
            dict.fromkeys(source.language for source in page.sources if source.language)
        )
        declared_language = structure.declared_language if structure is not None else None
        if page.fetch_status != "success":
            results.append(_unavailable_page(page, query_languages, declared_language, "failed"))
            continue
        if page.html is None:
            results.append(_unavailable_page(page, query_languages, declared_language, "unavailable"))
            continue

        extracted = (
            documents_by_id[page.page_id].extraction
            if documents is not None
            else extract_text(page.html)
        )
        text_by_section = dict(extracted.section_text)
        line_breaks: dict[int | None, list[int]] = {}
        for section_order, position in extracted.line_breaks:
            line_breaks.setdefault(section_order, []).append(position)
        paragraph_counts = dict(extracted.paragraph_counts)
        section_orders = sorted(
            set(text_by_section) | set(paragraph_counts),
            key=lambda value: -1 if value is None else value,
        )
        section_texts = {
            order: _normalize_section_text(
                "".join(text_by_section.get(order, ())), line_breaks.get(order, ())
            )
            for order in section_orders
        }
        metrics = tuple(
            SectionMetrics(
                heading_order=order,
                character_count=len(section_texts[order]),
                paragraph_count=paragraph_counts.get(order, 0),
            )
            for order in section_orders
        )
        visible_text = " ".join(section_texts.values())
        main_text = " ".join(
            fragment.text for fragment in extracted.fragments if fragment.zone == "main"
        )
        language_code, language_status, language_method, language_confidence = _identify_language(
            main_text or visible_text, declared_language
        )
        query_sources = _query_sources(page.sources, research_queries, language_code)
        query_matches = _match_queries(query_sources, text_by_section)
        lemmatizer_available = _simplemma_supports_language(language_code)
        fragment_starts = _fragment_starts(section_texts, extracted.fragments)
        token_occurrences, term_frequencies, lemma_frequencies, ngram_frequencies = (
            _analyze_lexical(
                section_texts,
                language_code if lemmatizer_available else None,
                fragment_starts,
            )
        )
        token_query_matches = _match_token_queries(
            query_sources, section_texts, token_occurrences,
            language_code if lemmatizer_available else None,
        )
        token_count = len(token_occurrences) if token_occurrences is not None else None
        if token_occurrences is not None:
            tokens_by_section: dict[int | None, list[TokenOccurrence]] = {}
            for token in token_occurrences:
                tokens_by_section.setdefault(token.section_order, []).append(token)
            metrics = tuple(
                replace(
                    metric,
                    token_count=len(tokens_by_section.get(metric.heading_order, ())),
                    unique_token_count=len({
                        token.form.casefold()
                        for token in tokens_by_section.get(metric.heading_order, ())
                    }),
                    lexical_diversity=(
                        len({(token.lemma or token.form).casefold() for token in tokens_by_section[metric.heading_order]})
                        / len(tokens_by_section[metric.heading_order])
                        if tokens_by_section.get(metric.heading_order) else None
                    ),
                )
                for metric in metrics
            )
        statuses = (
            ("language_identification", language_status),
            ("text_metrics", "computed"),
            ("exact_surface_query_match", "computed" if page.sources else "not_applicable"),
            ("tokenization", "computed"),
            ("lemmatization", "computed" if lemmatizer_available else _unsupported_status(language_code)),
            ("ngrams", "computed"),
        )
        results.append(
            LanguagePage(
                page_id=page.page_id,
                url=page.url,
                final_url=page.final_url,
                sources=page.sources,
                query_languages=query_languages,
                declared_language=declared_language,
                language_code=language_code,
                language_status=language_status,
                fetch_status=page.fetch_status,
                fetch_attempts=page.fetch_attempts,
                fetch_error=page.fetch_error,
                ingest_error=page.ingest_error,
                analysis_status="complete",
                character_count=sum(item.character_count for item in metrics),
                paragraph_count=sum(item.paragraph_count for item in metrics),
                sections=metrics,
                query_matches=query_matches,
                operation_statuses=statuses,
                language_method=language_method,
                language_confidence=language_confidence,
                token_count=token_count,
                unique_token_count=len({item.form.casefold() for item in token_occurrences})
                if token_occurrences is not None else None,
                lexical_diversity=(
                    len({(item.lemma or item.form).casefold() for item in token_occurrences}) / token_count
                    if token_count else None
                ),
                tokens=token_occurrences,
                term_frequencies=term_frequencies,
                lemma_frequencies=lemma_frequencies,
                ngram_frequencies=ngram_frequencies,
                token_query_matches=token_query_matches,
            )
        )
    return tuple(results)


def _unavailable_page(
    page: IngestedPage,
    query_languages: tuple[str, ...],
    declared_language: str | None,
    status: str,
) -> LanguagePage:
    operation_statuses = (
        ("language_identification", "unavailable"),
        ("text_metrics", "unavailable"),
        ("exact_surface_query_match", "unavailable"),
        ("tokenization", "unavailable"),
        ("lemmatization", "unavailable"),
        ("ngrams", "unavailable"),
    )
    return LanguagePage(
        page_id=page.page_id,
        url=page.url,
        final_url=page.final_url,
        sources=page.sources,
        query_languages=query_languages,
        declared_language=declared_language,
        language_code=None,
        language_status="unavailable",
        fetch_status=page.fetch_status,
        fetch_attempts=page.fetch_attempts,
        fetch_error=page.fetch_error,
        ingest_error=page.ingest_error,
        analysis_status=status,
        character_count=None,
        paragraph_count=None,
        sections=(),
        query_matches=None,
        operation_statuses=operation_statuses,
    )


@lru_cache(maxsize=1)
def _language_detector():
    return LanguageDetectorBuilder.from_all_languages().with_minimum_relative_distance(0.25).build()


@lru_cache(maxsize=128)
def _simplemma_supports_language(language_code: str | None) -> bool:
    if language_code is None:
        return False
    try:
        simplemma.lemmatize("brefcheck", language_code, low_memory=True)
    except ValueError as error:
        if str(error).startswith("Unsupported language:"):
            return False
        raise
    return True


def _identify_language(
    text: str, declared: str | None
) -> tuple[str | None, str, str, float | None]:
    detector = _language_detector()
    detected = detector.detect_language_of(text) if text.strip() else None
    if detected is not None:
        iso_code = detected.iso_code_639_1 or detected.iso_code_639_3
        code = iso_code.name.lower()
        confidence = detector.compute_language_confidence_values(text)[0].value
        declared_code = declared.split("-")[0].lower() if declared else None
        return code, "declared" if declared_code == code else "detected", "lingua", confidence
    if declared:
        return declared.split("-")[0].lower(), "declared", "html", None
    return None, "undetermined", "lingua", None


def _unsupported_status(language_code: str | None) -> str:
    return "unsupported_language" if language_code is not None else "undetermined"


def _normalize_section_text(text: str, line_breaks: Sequence[int]) -> str:
    parts = []
    start = 0
    for position in sorted(set(line_breaks)):
        parts.append(" ".join(text[start:position].split()))
        start = position + 1 if text[position:position + 1] == "\n" else position
    parts.append(" ".join(text[start:].split()))
    return "\n".join(part for part in parts if part)


def _tokenize(text: str) -> list[str]:
    """Use Simplemma's tokenizer, splitting unspaced scripts by grapheme fallback."""
    tokens = []
    for token in simplemma.simple_tokenizer(text):
        if not any(_is_unspaced_script(character) for character in token):
            tokens.append(token)
            continue
        cluster = ""
        for character in token:
            if unicodedata.combining(character) and cluster:
                cluster += character
            else:
                if cluster:
                    tokens.append(cluster)
                cluster = character
        if cluster:
            tokens.append(cluster)
    return tokens


def _is_unspaced_script(character: str) -> bool:
    codepoint = ord(character)
    return (
        0x3400 <= codepoint <= 0x9FFF
        or 0xF900 <= codepoint <= 0xFAFF
        or 0x3040 <= codepoint <= 0x30FF
        or 0x31F0 <= codepoint <= 0x31FF
        or 0x1100 <= codepoint <= 0x11FF
        or 0xAC00 <= codepoint <= 0xD7AF
        or 0x0E00 <= codepoint <= 0x0E7F
    )


def _fragment_starts(
    section_texts: dict[int | None, str], fragments: Sequence[TextFragment]
) -> dict[int | None, tuple[int, ...]]:
    starts: dict[int | None, list[int]] = {}
    cursors: dict[int | None, int] = {}
    for fragment in fragments:
        text = " ".join(fragment.text.split())
        section = fragment.section_order
        section_text = section_texts.get(section, "")
        position = section_text.find(text, cursors.get(section, 0))
        if position < 0 and text:
            position = section_text.find(text)
        if position < 0:
            continue
        starts.setdefault(section, []).append(position)
        cursors[section] = position + len(text)
    return {section: tuple(sorted(set(values))) for section, values in starts.items()}


def _analyze_lexical(
    section_texts: dict[int | None, str],
    language_code: str | None,
    fragment_starts: dict[int | None, tuple[int, ...]],
) -> tuple[
    tuple[TokenOccurrence, ...],
    tuple[TermFrequency, ...],
    tuple[TermFrequency, ...],
    tuple[NgramFrequency, ...],
]:
    tokens = []
    for section_order, text in section_texts.items():
        cursor = 0
        sentence_order = 0
        block_order = 0
        next_boundary = 0
        boundaries = fragment_starts.get(section_order, ())
        previous_end = 0
        for form in _tokenize(text):
            start = text.find(form, cursor)
            if start < 0:
                continue
            while next_boundary < len(boundaries) and start >= boundaries[next_boundary]:
                block_order += 1
                sentence_order = 0
                next_boundary += 1
            if any(character in ".!?。！？\n" for character in text[previous_end:start]):
                sentence_order += 1
            cursor = start + len(form)
            previous_end = cursor
            if not any(character.isalpha() for character in form):
                if any(character in ".!?。！？" for character in form):
                    sentence_order += 1
                continue
            lemma = (
                simplemma.lemmatize(form, language_code, low_memory=True)
                if language_code is not None else None
            )
            tokens.append(TokenOccurrence(
                section_order, len(tokens), form, lemma, start, cursor,
                sentence_order, block_order,
            ))

    term_counts: Counter[tuple[int | None, str]] = Counter()
    lemma_counts: Counter[tuple[int | None, str]] = Counter()
    ngram_counts: Counter[tuple[int | None, int, str]] = Counter()
    words_by_section: dict[int | None, list[TokenOccurrence]] = {}
    for token in tokens:
        term_counts[(token.section_order, token.form)] += 1
        if token.lemma is not None:
            lemma_counts[(token.section_order, token.lemma.casefold())] += 1
        words_by_section.setdefault(token.section_order, []).append(token)
    for section_order, words in words_by_section.items():
        sentences: dict[tuple[int, int], list[TokenOccurrence]] = {}
        for word in words:
            sentences.setdefault((word.block_order, word.sentence_order), []).append(word)
        for sentence in sentences.values():
            lemmas = [(word.lemma or word.form).casefold() for word in sentence]
            for size in range(1, 4):
                for index in range(len(lemmas) - size + 1):
                    ngram_counts[(section_order, size, " ".join(lemmas[index : index + size]))] += 1

    return (
        tuple(tokens),
        tuple(TermFrequency(section, term, count) for (section, term), count in term_counts.items()),
        tuple(TermFrequency(section, term, count) for (section, term), count in lemma_counts.items()),
        tuple(NgramFrequency(section, size, term, count) for (section, size, term), count in ngram_counts.items()),
    )


def _match_token_queries(
    sources: tuple[tuple[SerpSource, str], ...],
    section_texts: dict[int | None, str],
    tokens: tuple[TokenOccurrence, ...],
    language_code: str | None,
) -> tuple[TokenQueryMatch, ...]:
    tokens_by_section: dict[int | None, list[TokenOccurrence]] = {}
    for token in tokens:
        tokens_by_section.setdefault(token.section_order, []).append(token)
    results = []
    for source, scope in sources:
        query_forms = [
            token for token in _tokenize(source.query)
            if any(character.isalpha() for character in token)
        ]
        normalized_query = [token.casefold() for token in query_forms]
        normalized_lemmas = (
            [simplemma.lemmatize(token, language_code, low_memory=True).casefold() for token in query_forms]
            if language_code is not None else []
        )
        exact_count = lemma_count = 0
        contexts = []
        for section_order, section_tokens in tokens_by_section.items():
            forms = [token.form.casefold() for token in section_tokens]
            lemmas = [token.lemma.casefold() for token in section_tokens if token.lemma is not None]
            exact_count += _phrase_occurrences(forms, normalized_query)
            for index in _phrase_positions(lemmas, normalized_lemmas):
                lemma_count += 1
                if len(contexts) < _MAX_CONTEXTS_PER_QUERY:
                    start = section_tokens[index].start
                    end = section_tokens[index + len(normalized_lemmas) - 1].end
                    contexts.append(QueryOccurrence(section_order, _context(section_texts[section_order], start, end - start)))
        results.append(
            TokenQueryMatch(
                source, exact_count, lemma_count, tuple(contexts),
                tuple(normalized_lemmas if language_code is not None else normalized_query),
                scope,
            )
        )
    return tuple(results)


def _phrase_occurrences(values: list[str], phrase: list[str]) -> int:
    return len(_phrase_positions(values, phrase))


def _phrase_positions(values: list[str], phrase: list[str]) -> list[int]:
    if not phrase:
        return []
    width = len(phrase)
    return [index for index in range(len(values) - width + 1) if values[index : index + width] == phrase]


def _query_sources(
    page_sources: tuple[SerpSource, ...],
    research_queries: Sequence[SerpSource] | None,
    language_code: str | None,
) -> tuple[tuple[SerpSource, str], ...]:
    selected = []
    keys = set()
    clusters = {source.cluster_id for source in page_sources}
    for source, scope in (
        *((source, "serp_provenance") for source in page_sources),
        *((source, "cluster_query") for source in research_queries or ()),
    ):
        if scope == "cluster_query":
            if source.cluster_id not in clusters:
                continue
            if language_code and source.language and source.language.split("-")[0].lower() != language_code:
                continue
        key = (source.cluster_id, " ".join(source.query.casefold().split()), source.geo, source.language)
        if key not in keys:
            selected.append((source, scope))
            keys.add(key)
    return tuple(selected)


def _match_queries(
    sources: tuple[tuple[SerpSource, str], ...], text_by_section: dict[int | None, list[str]]
) -> tuple[QueryMatch, ...]:
    matches = []
    for source, scope in sources:
        query = _normalize_text(source.query).casefold()
        occurrences = []
        occurrence_count = 0
        if query:
            for section_order, chunks in text_by_section.items():
                text = _normalize_text("".join(chunks))
                folded_text = text.casefold()
                start = 0
                while (position := folded_text.find(query, start)) >= 0:
                    end = position + len(query)
                    left_boundary = position == 0 or not _is_word_character(folded_text[position - 1])
                    right_boundary = end == len(folded_text) or not _is_word_character(folded_text[end])
                    if left_boundary and right_boundary:
                        occurrence_count += 1
                    if left_boundary and right_boundary and len(occurrences) < _MAX_CONTEXTS_PER_QUERY:
                        occurrences.append(
                            QueryOccurrence(
                                section_order,
                                _context(text, position, len(query)),
                            )
                        )
                    start = position + len(query)
        matches.append(QueryMatch(source, occurrence_count, tuple(occurrences), scope))
    return tuple(matches)


def _is_word_character(character: str) -> bool:
    return character.isalnum() or character == "_"


def _context(text: str, position: int, query_length: int) -> str:
    if len(text) <= _MAX_CONTEXT_LENGTH:
        return text
    center = position + query_length // 2
    start = max(0, center - _MAX_CONTEXT_LENGTH // 2)
    end = min(len(text), start + _MAX_CONTEXT_LENGTH)
    return text[max(0, end - _MAX_CONTEXT_LENGTH) : end]


def _normalize_text(value: str) -> str:
    return " ".join(value.split())
