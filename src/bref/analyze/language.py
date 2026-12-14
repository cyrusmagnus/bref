from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from html.parser import HTMLParser
from importlib.resources import files

import simplemma
from lingua import LanguageDetectorBuilder

from bref.analyze.ingest import IngestedPage
from bref.analyze.structure import StructurePage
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


@dataclass(frozen=True)
class TokenOccurrence:
    section_order: int | None
    order: int
    form: str
    lemma: str
    start: int
    end: int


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


_IGNORED_TAGS = {"script", "style", "title"}
_MAX_CONTEXTS_PER_QUERY = 5
_MAX_CONTEXT_LENGTH = 160
_BLOCK_TAGS = {
    "address", "article", "blockquote", "br", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "td", "th", "tr", "ul",
}


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.current_section: int | None = None
        self._heading_count = 0
        self._ignored_tag: str | None = None
        self._paragraph: tuple[int | None, list[str]] | None = None
        self.text: dict[int | None, list[str]] = {}
        self.paragraphs: dict[int | None, int] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored_tag is not None:
            return
        if tag in _IGNORED_TAGS:
            self._ignored_tag = tag
            return
        if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self.current_section = self._heading_count
            self._heading_count += 1
        if tag in _BLOCK_TAGS:
            self._append(" ")
        if tag == "p" and self._paragraph is None:
            self._paragraph = (self.current_section, [])

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_tag is not None:
            if tag == self._ignored_tag:
                self._ignored_tag = None
            return
        if tag == "p":
            self._finish_paragraph()
        if tag in _BLOCK_TAGS:
            self._append(" ")

    def handle_data(self, data: str) -> None:
        if self._ignored_tag is not None:
            return
        self._append(data)
        if self._paragraph is not None:
            self._paragraph[1].append(data)

    def finish(self) -> None:
        self._finish_paragraph()

    def _append(self, text: str) -> None:
        self.text.setdefault(self.current_section, []).append(text)

    def _finish_paragraph(self) -> None:
        if self._paragraph is None:
            return
        section, chunks = self._paragraph
        if " ".join("".join(chunks).split()):
            self.paragraphs[section] = self.paragraphs.get(section, 0) + 1
        self._paragraph = None


def analyze_language(
    pages: Sequence[IngestedPage], structures: Sequence[StructurePage]
) -> tuple[LanguagePage, ...]:
    structures_by_id = {structure.page_id: structure for structure in structures}
    if len(structures_by_id) != len(structures):
        raise ValueError("Structure pages must have unique page IDs.")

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

        parser = _TextParser()
        parser.feed(page.html)
        parser.close()
        parser.finish()
        section_orders = sorted(
            set(parser.text) | set(parser.paragraphs),
            key=lambda value: -1 if value is None else value,
        )
        section_texts = {
            order: " ".join("".join(parser.text.get(order, ())).split())
            for order in section_orders
        }
        metrics = tuple(
            SectionMetrics(
                heading_order=order,
                character_count=len(section_texts[order]),
                paragraph_count=parser.paragraphs.get(order, 0),
            )
            for order in section_orders
        )
        visible_text = " ".join(section_texts.values())
        language_code, language_status, language_method, language_confidence = _identify_language(
            visible_text, declared_language
        )
        query_matches = _match_queries(page.sources, parser.text)
        supported = language_code is not None and language_code in _simplemma_languages()
        if supported:
            token_occurrences, term_frequencies, lemma_frequencies, ngram_frequencies = (
                _analyze_lexical(section_texts, language_code)
            )
            token_query_matches = _match_token_queries(
                page.sources, section_texts, token_occurrences, language_code
            )
        else:
            token_occurrences = term_frequencies = lemma_frequencies = None
            ngram_frequencies = token_query_matches = None
        token_count = len(token_occurrences) if token_occurrences is not None else None
        lemma_count = len({item.lemma for item in token_occurrences}) if token_occurrences else 0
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
                        len({token.lemma for token in tokens_by_section[metric.heading_order]})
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
            ("tokenization", "computed" if supported else _unsupported_status(language_code)),
            ("lemmatization", "computed" if supported else _unsupported_status(language_code)),
            ("ngrams", "computed" if supported else _unsupported_status(language_code)),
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
                analysis_status=("complete" if supported and language_status != "undetermined" else "partial"),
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
                lexical_diversity=lemma_count / token_count if token_count else None,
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


@lru_cache(maxsize=1)
def _simplemma_languages() -> frozenset[str]:
    data = files("simplemma").joinpath("strategies", "dictionaries", "data")
    return frozenset(
        item.name.removesuffix(".plzma")
        for item in data.iterdir()
        if item.name.endswith(".plzma")
    )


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


def _analyze_lexical(
    section_texts: dict[int | None, str], language_code: str | None
) -> tuple[
    tuple[TokenOccurrence, ...],
    tuple[TermFrequency, ...],
    tuple[TermFrequency, ...],
    tuple[NgramFrequency, ...],
]:
    tokens = []
    for section_order, text in section_texts.items():
        cursor = 0
        for form in simplemma.simple_tokenizer(text):
            start = text.find(form, cursor)
            if start < 0:
                continue
            cursor = start + len(form)
            if not any(character.isalpha() for character in form):
                continue
            lemma = simplemma.lemmatize(form, language_code, low_memory=True)
            tokens.append(TokenOccurrence(section_order, len(tokens), form, lemma, start, cursor))

    term_counts: Counter[tuple[int | None, str]] = Counter()
    lemma_counts: Counter[tuple[int | None, str]] = Counter()
    ngram_counts: Counter[tuple[int | None, int, str]] = Counter()
    words_by_section: dict[int | None, list[TokenOccurrence]] = {}
    for token in tokens:
        term_counts[(token.section_order, token.form)] += 1
        lemma_counts[(token.section_order, token.lemma.casefold())] += 1
        words_by_section.setdefault(token.section_order, []).append(token)
    for section_order, words in words_by_section.items():
        lemmas = [word.lemma.casefold() for word in words]
        for size in (1, 2, 3):
            for index in range(len(lemmas) - size + 1):
                ngram_counts[(section_order, size, " ".join(lemmas[index : index + size]))] += 1

    return (
        tuple(tokens),
        tuple(TermFrequency(section, term, count) for (section, term), count in term_counts.items()),
        tuple(TermFrequency(section, term, count) for (section, term), count in lemma_counts.items()),
        tuple(NgramFrequency(section, size, term, count) for (section, size, term), count in ngram_counts.items()),
    )


def _match_token_queries(
    sources: tuple[SerpSource, ...],
    section_texts: dict[int | None, str],
    tokens: tuple[TokenOccurrence, ...],
    language_code: str,
) -> tuple[TokenQueryMatch, ...]:
    tokens_by_section: dict[int | None, list[TokenOccurrence]] = {}
    for token in tokens:
        tokens_by_section.setdefault(token.section_order, []).append(token)
    results = []
    for source in sources:
        query_forms = [
            token for token in simplemma.simple_tokenizer(source.query)
            if any(character.isalpha() for character in token)
        ]
        normalized_query = [token.casefold() for token in query_forms]
        normalized_lemmas = [
            simplemma.lemmatize(token, language_code, low_memory=True).casefold()
            for token in query_forms
        ]
        exact_count = lemma_count = 0
        contexts = []
        for section_order, section_tokens in tokens_by_section.items():
            forms = [token.form.casefold() for token in section_tokens]
            lemmas = [token.lemma.casefold() for token in section_tokens]
            exact_count += _phrase_occurrences(forms, normalized_query)
            for index in _phrase_positions(lemmas, normalized_lemmas):
                lemma_count += 1
                if len(contexts) < _MAX_CONTEXTS_PER_QUERY:
                    start = section_tokens[index].start
                    end = section_tokens[index + len(normalized_lemmas) - 1].end
                    contexts.append(QueryOccurrence(section_order, _context(section_texts[section_order], start, end - start)))
        results.append(
            TokenQueryMatch(
                source, exact_count, lemma_count, tuple(contexts), tuple(normalized_lemmas)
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


def _match_queries(
    sources: tuple[SerpSource, ...], text_by_section: dict[int | None, list[str]]
) -> tuple[QueryMatch, ...]:
    matches = []
    for source in sources:
        query = _normalize_text(source.query).casefold()
        occurrences = []
        occurrence_count = 0
        if query:
            for section_order, chunks in text_by_section.items():
                text = _normalize_text("".join(chunks))
                folded_text = text.casefold()
                start = 0
                while (position := folded_text.find(query, start)) >= 0:
                    occurrence_count += 1
                    if len(occurrences) < _MAX_CONTEXTS_PER_QUERY:
                        occurrences.append(
                            QueryOccurrence(
                                section_order,
                                _context(text, position, len(query)),
                            )
                        )
                    start = position + len(query)
        matches.append(QueryMatch(source, occurrence_count, tuple(occurrences)))
    return tuple(matches)


def _context(text: str, position: int, query_length: int) -> str:
    if len(text) <= _MAX_CONTEXT_LENGTH:
        return text
    center = position + query_length // 2
    start = max(0, center - _MAX_CONTEXT_LENGTH // 2)
    end = min(len(text), start + _MAX_CONTEXT_LENGTH)
    return text[max(0, end - _MAX_CONTEXT_LENGTH) : end]


def _normalize_text(value: str) -> str:
    return " ".join(value.split())
