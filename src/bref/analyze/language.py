import re
import unicodedata
import warnings
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from importlib.metadata import version

import simplemma
from lingua import LanguageDetectorBuilder

from bref.analyze.document import CanonicalDocument, DocumentFragment, build_document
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
    match_type: str = "surface"
    occurrence_id: str | None = None
    query_id: str | None = None
    page_id: str | None = None
    section_id: str | None = None
    fragment_id: str | None = None
    sentence_id: str | None = None
    token_start: int | None = None
    token_end: int | None = None
    document_char_start: int | None = None
    document_char_end: int | None = None
    raw_match: str | None = None


@dataclass(frozen=True)
class QueryMatch:
    source: SerpSource
    occurrence_count: int
    occurrences: tuple[QueryOccurrence, ...]
    match_scope: str = "serp_provenance"


@dataclass(frozen=True, slots=True)
class TokenOccurrence:
    section_order: int | None
    order: int
    form: str
    lemma: str | None
    start: int
    end: int
    sentence_order: int = 0
    block_order: int = 0
    token_kind: str = "word"
    document_char_start: int | None = None
    document_char_end: int | None = None
    section_id: str | None = None
    fragment_id: str | None = None
    zone: str | None = None


@dataclass(frozen=True)
class SourceToken:
    occurrence_id: str
    section_order: int | None
    order: int
    form: str
    token_kind: str
    start: int
    end: int
    document_char_start: int | None
    document_char_end: int | None
    section_id: str | None
    fragment_id: str | None
    zone: str | None
    context: str


@dataclass(frozen=True)
class KwicOccurrence:
    occurrence_id: str
    page_id: str
    term: str
    match_type: str
    raw_match: str
    context: str
    section_id: str | None
    fragment_id: str | None
    sentence_id: str | None
    token_start: int
    token_end: int
    document_char_start: int
    document_char_end: int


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
    representation: str = "surface"


@dataclass(frozen=True)
class TokenQueryMatch:
    source: SerpSource
    token_occurrence_count: int
    lemma_occurrence_count: int
    occurrences: tuple[QueryOccurrence, ...]
    query_terms: tuple[str, ...] = ()
    match_scope: str = "serp_provenance"
    unordered_occurrence_count: int = 0
    unordered_occurrences: tuple[QueryOccurrence, ...] = ()


@dataclass(frozen=True)
class SegmentationSegment:
    document_char_start: int
    document_char_end: int
    language: str | None
    method: str
    quality: str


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
    source_tokens: tuple[SourceToken, ...] | None = None
    term_frequencies: tuple[TermFrequency, ...] | None = None
    lemma_frequencies: tuple[TermFrequency, ...] | None = None
    ngram_frequencies: tuple[NgramFrequency, ...] | None = None
    token_query_matches: tuple[TokenQueryMatch, ...] | None = None
    language_confidence: float | None = None
    token_offset_basis: str = "normalized_text_within_section"
    tokenizer_method: str = "unavailable"
    tokenizer_language: str | None = None
    tokenizer_version: str | None = None
    segmentation_quality_status: str = "unavailable"
    token_unit: str = "unavailable"
    tokenization_warnings: tuple[str, ...] = ()
    segmentation_segments: tuple[SegmentationSegment, ...] = ()


_MAX_CONTEXT_LENGTH = 160


def find_kwic(
    page: LanguagePage,
    term: str,
    *,
    representation: str = "surface",
    document_text: str | None = None,
) -> tuple[KwicOccurrence, ...]:
    """Return every exact token-sequence KWIC hit without crossing sentence blocks."""
    return find_kwic_many(
        page, (term,), representation=representation, document_text=document_text
    )[term]


def find_kwic_many(
    page: LanguagePage,
    terms: Sequence[str],
    *,
    representation: str = "surface",
    document_text: str | None = None,
) -> dict[str, tuple[KwicOccurrence, ...]]:
    """Find many exact token phrases while building source indexes only once."""
    if representation not in {"surface", "lemma"}:
        raise ValueError("representation must be 'surface' or 'lemma'.")
    unique_terms = tuple(dict.fromkeys(terms))
    queries_by_length: dict[int, dict[tuple[str, ...], list[str]]] = {}
    for term in unique_terms:
        query_forms = tuple(
            token.casefold() for token in _tokenize(term, page.language_code)
            if any(character.isalnum() for character in token)
        )
        if not query_forms:
            raise ValueError("term must contain at least one word or number token.")
        if representation == "lemma":
            if not _simplemma_supports_language(page.language_code):
                return {item: () for item in unique_terms}
            query_forms = tuple(
                simplemma.lemmatize(token, page.language_code, low_memory=True).casefold()
                if any(character.isalpha() for character in token) else token
                for token in query_forms
            )
        queries_by_length.setdefault(len(query_forms), {}).setdefault(query_forms, []).append(term)

    results = {term: [] for term in unique_terms}
    if not unique_terms or page.tokens is None or page.source_tokens is None:
        return {term: tuple(matches) for term, matches in results.items()}

    source_by_span = {
        (token.document_char_start, token.document_char_end): token
        for token in page.source_tokens
    }
    groups: dict[tuple[int | None, int, int], list[TokenOccurrence]] = {}
    for token in page.tokens:
        groups.setdefault(
            (token.section_order, token.block_order, token.sentence_order), []
        ).append(token)

    for group in groups.values():
        forms = [
            (token.form if representation == "surface" else token.lemma or "").casefold()
            for token in group
        ]
        for start_index in range(len(group)):
            for length, patterns in queries_by_length.items():
                end_index = start_index + length
                if end_index > len(group):
                    continue
                for term in patterns.get(tuple(forms[start_index:end_index]), ()):
                    matched = group[start_index:end_index]
                    first, last = matched[0], matched[-1]
                    source_token = source_by_span.get((first.document_char_start, first.document_char_end))
                    if source_token is None or first.document_char_start is None or last.document_char_end is None:
                        continue
                    document_start, document_end = first.document_char_start, last.document_char_end
                    raw_match = (
                        document_text[document_start:document_end]
                        if document_text is not None
                        else " ".join(token.form for token in matched)
                    )
                    context = (
                        _context(document_text, document_start, document_end - document_start)
                        if document_text is not None else source_token.context
                    )
                    identity = (
                        f"{page.page_id}:{representation}:{term.casefold()}:{document_start}:{document_end}"
                    )
                    results[term].append(KwicOccurrence(
                        occurrence_id=f"kwic:{sha256(identity.encode()).hexdigest()[:20]}",
                        page_id=page.page_id,
                        term=term,
                        match_type=f"{representation}_tokens",
                        raw_match=raw_match,
                        context=context,
                        section_id=first.section_id,
                        fragment_id=(first.fragment_id if all(token.fragment_id == first.fragment_id for token in matched) else None),
                        sentence_id=f"{first.section_id}:block:{first.block_order}:sentence:{first.sentence_order}",
                        token_start=first.order,
                        token_end=last.order + 1,
                        document_char_start=document_start,
                        document_char_end=document_end,
                    ))
    return {term: tuple(matches) for term, matches in results.items()}
def analyze_language(
    pages: Sequence[IngestedPage],
    structures: Sequence[StructurePage],
    documents: Sequence[CanonicalDocument] | None = None,
    research_queries: Sequence[SerpSource] | None = None,
    max_ngram_size: int = 5,
) -> tuple[LanguagePage, ...]:
    if max_ngram_size < 1:
        raise ValueError("max_ngram_size must be a positive integer.")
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

        document = documents_by_id.get(page.page_id) or build_document(page)
        extracted = document.extraction
        paragraph_counts = dict(extracted.paragraph_counts)
        section_texts: dict[int | None, str] = {}
        source_offsets: dict[int | None, tuple[int, ...]] = {}
        section_ids: dict[int | None, str] = {}
        for section in document.sections:
            section_texts[section.order], source_offsets[section.order] = _normalize_with_offsets(
                document.text[section.char_start:section.char_end], section.char_start
            )
            section_ids[section.order] = section.section_id
        section_orders = sorted(
            set(section_texts) | set(paragraph_counts),
            key=lambda value: -1 if value is None else value,
        )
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
        (
            tokenizer_method,
            token_unit,
            segmentation_quality,
            tokenizer_version,
        ) = _segmentation_metadata(visible_text, language_code)
        query_sources = _query_sources(page.sources, research_queries, language_code)
        surface_blocks: dict[int | None, list[DocumentFragment]] = {}
        section_orders_by_id = {section.section_id: section.order for section in document.sections}
        fragments_by_id = {fragment.fragment_id: fragment for fragment in document.fragments}
        for fragment in document.fragments:
            has_nested_block = any(
                fragments_by_id[child_id].kind in _BLOCK_FRAGMENT_KINDS - {"generic_text"}
                for child_id in fragment.child_fragment_ids
                if child_id in fragments_by_id
            )
            if fragment.kind in _BLOCK_FRAGMENT_KINDS and not has_nested_block:
                section_order = section_orders_by_id.get(fragment.section_id)
                surface_blocks.setdefault(section_order, []).append(fragment)
        lemmatizer_available = _simplemma_supports_language(language_code)
        fragment_boundaries = _fragment_boundaries(document, source_offsets)
        with warnings.catch_warnings(record=True) as captured_warnings:
            warnings.simplefilter("always", RuntimeWarning)
            token_occurrences, source_tokens, term_frequencies, lemma_frequencies, ngram_frequencies = (
                _analyze_lexical(
                    section_texts,
                    language_code if lemmatizer_available else None,
                    fragment_boundaries,
                    source_offsets,
                    section_ids,
                    document.fragments,
                    max_ngram_size,
                    page.page_id,
                    document.text,
                    language_code,
                )
            )
            query_matches = _match_queries(
                page.page_id, document.text, query_sources, surface_blocks, token_occurrences
            )
            token_query_matches = _match_token_queries(
                query_sources, section_texts, token_occurrences,
                language_code if lemmatizer_available else None, page.page_id, document.text,
                tokenizer_language_code=language_code,
            )
        tokenization_warnings = tuple(dict.fromkeys(str(item.message) for item in captured_warnings))
        segmentation_segments = _segmentation_segments(document.text, language_code)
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
            ("tokenization", "partial" if tokenization_warnings else "computed"),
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
                analysis_status="partial" if tokenization_warnings else "complete",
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
                source_tokens=source_tokens,
                term_frequencies=term_frequencies,
                lemma_frequencies=lemma_frequencies,
                ngram_frequencies=ngram_frequencies,
                token_query_matches=token_query_matches,
                tokenizer_method=tokenizer_method,
                tokenizer_language=language_code,
                tokenizer_version=tokenizer_version,
                segmentation_quality_status=segmentation_quality,
                token_unit=token_unit,
                tokenization_warnings=tokenization_warnings,
                segmentation_segments=segmentation_segments,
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


def _normalize_with_offsets(text: str, document_start: int) -> tuple[str, tuple[int, ...]]:
    normalized: list[str] = []
    offsets: list[int] = []
    for index, character in enumerate(text):
        if character.isspace():
            if not normalized:
                continue
            replacement = "\n" if character in "\r\n" else " "
            if normalized[-1].isspace():
                if replacement == "\n":
                    normalized[-1] = "\n"
                    offsets[-1] = document_start + index
            else:
                normalized.append(replacement)
                offsets.append(document_start + index)
        else:
            normalized.append(character)
            offsets.append(document_start + index)
    if normalized and normalized[-1].isspace():
        normalized.pop()
        offsets.pop()
    return "".join(normalized), tuple(offsets)


def _segmentation_metadata(
    text: str, language_code: str | None
) -> tuple[str, str, str, str]:
    discovered = tuple(dict.fromkeys(adapter for _, _, adapter in _script_runs(text, language_code) if adapter))
    declared = (language_code or "").split("-")[0].lower()
    if len(discovered) > 1 or any(adapter != declared for adapter in discovered):
        methods = tuple(_SEGMENTER_METADATA[adapter] for adapter in discovered)
        method = "+".join(item[0] for item in methods) or "simplemma.simple_tokenizer"
        distributions = tuple(dict.fromkeys(item[1] for item in methods))
        versions = ";".join(f"{distribution}={version(distribution)}" for distribution in distributions)
        return method, "mixed", "mixed_script_word_segmentation", versions
    adapter = _segmenter_language(text, language_code)
    if adapter is not None:
        method, distribution, quality = _SEGMENTER_METADATA[adapter]
        has_word_script = any(
            character.isalpha() and not _is_unspaced_script(character) for character in text
        )
        unit = "mixed" if has_word_script else "word"
        status = "mixed_script_word_segmentation" if unit == "mixed" else quality
        return method, unit, status, version(distribution)

    has_grapheme_fallback = any(_is_unspaced_script(character) for character in text)
    if not has_grapheme_fallback:
        return "simplemma.simple_tokenizer", "word", "baseline", version("simplemma")
    has_word_script = any(
        character.isalpha() and not _is_unspaced_script(character) for character in text
    )
    unit = "mixed" if has_word_script else "grapheme"
    return "simplemma_with_grapheme_fallback", unit, "fallback", version("simplemma")


def _casefold_with_offsets(text: str, offsets: tuple[int, ...]) -> tuple[str, tuple[int, ...]]:
    folded = []
    folded_offsets = []
    for character, offset in zip(text, offsets, strict=True):
        value = character.casefold()
        folded.extend(value)
        folded_offsets.extend([offset] * len(value))
    return "".join(folded), tuple(folded_offsets)


def _build_fragment_indexes(fragments: tuple[DocumentFragment, ...]):
    grouped = {}
    for fragment in fragments:
        grouped.setdefault(fragment.section_id, []).append(fragment)
    indexes = {}
    for section_id, items in grouped.items():
        items.sort(key=lambda item: (item.char_start, -item.char_end))
        max_ends = []
        maximum = -1
        for item in items:
            maximum = max(maximum, item.char_end)
            max_ends.append(maximum)
        indexes[section_id] = (
            [item.char_start for item in items],
            items,
            max_ends,
        )
    return indexes


def _smallest_containing_fragment(index, start, end):
    if index is None or start is None or end is None:
        return None
    starts, items, max_ends = index
    position = bisect_right(starts, start) - 1
    best = None
    while position >= 0 and max_ends[position] >= end:
        fragment = items[position]
        if fragment.char_end >= end and (
            best is None
            or fragment.char_end - fragment.char_start < best.char_end - best.char_start
        ):
            best = fragment
        position -= 1
    return best


_SEGMENTER_METADATA = {
    "zh": ("jieba.tokenize", "jieba", "dictionary_word_segmentation"),
    "ja": ("tinysegmenter.TinySegmenter.tokenize", "tinysegmenter", "rule_word_segmentation"),
    "ko": ("kiwipiepy.Kiwi.tokenize", "kiwipiepy", "model_word_segmentation"),
    "th": ("pythainlp.newmm", "pythainlp", "dictionary_word_segmentation"),
}


def _segmenter_language(text: str, language_code: str | None) -> str | None:
    language = (language_code or "").split("-")[0].lower()
    if language in _SEGMENTER_METADATA:
        return language
    if language_code:
        return None
    if any(0x0E00 <= ord(character) <= 0x0E7F for character in text):
        return "th"
    if any(0x1100 <= ord(character) <= 0x11FF or 0xAC00 <= ord(character) <= 0xD7AF for character in text):
        return "ko"
    if any(0x3040 <= ord(character) <= 0x30FF or 0x31F0 <= ord(character) <= 0x31FF for character in text):
        return "ja"
    if any(0x3400 <= ord(character) <= 0x9FFF or 0xF900 <= ord(character) <= 0xFAFF for character in text):
        return "zh"
    return None


@lru_cache(maxsize=1)
def _kiwi():
    from kiwipiepy import Kiwi

    return Kiwi()


def _tokenize_with_offsets(text: str, language_code: str | None) -> list[tuple[str, int, int]]:
    runs = _script_runs(text, language_code)
    if len({adapter for _, _, adapter in runs if adapter is not None}) > 1 or any(
        adapter is not None and adapter != (language_code or "").split("-")[0].lower()
        for _, _, adapter in runs
    ):
        raw = []
        for start, end, adapter in runs:
            segment = text[start:end]
            spans = _tokenize_single(segment, adapter or language_code)
            raw.extend((form, start + left, start + right) for form, left, right in spans)
    else:
        raw = _tokenize_single(text, language_code)
    return _recover_uncovered_tokens(text, raw, language_code)


def _tokenize_single(text: str, language_code: str | None) -> list[tuple[str, int, int]]:
    adapter = _segmenter_language(text, language_code)
    if adapter == "zh":
        import jieba

        return [(word, start, end) for word, start, end in jieba.tokenize(text, HMM=False) if word and not word.isspace()]
    if adapter == "ja":
        from tinysegmenter import TinySegmenter

        return _align_tokens(text, TinySegmenter().tokenize(text))
    if adapter == "ko":
        return [
            (text[start:end], start, end)
            for token in _kiwi().tokenize(text)
            for start, end in _split_whitespace_spans(text, token.start, token.start + token.len)
        ]
    if adapter == "th":
        from pythainlp.tokenize import word_tokenize

        return _align_tokens(text, word_tokenize(text, engine="newmm", keep_whitespace=False))
    return _align_tokens(text, _grapheme_fallback_tokens(text))


def _script_runs(text: str, language_code: str | None):
    language = (language_code or "").split("-")[0].lower()
    has_kana = any(0x3040 <= ord(character) <= 0x30FF or 0x31F0 <= ord(character) <= 0x31FF for character in text)
    japanese = language == "ja" or (language != "zh" and has_kana)
    labels = []
    for character in text:
        codepoint = ord(character)
        if 0x0E00 <= codepoint <= 0x0E7F:
            labels.append("th")
        elif 0x1100 <= codepoint <= 0x11FF or 0xAC00 <= codepoint <= 0xD7AF:
            labels.append("ko")
        elif 0x3040 <= codepoint <= 0x30FF or 0x31F0 <= codepoint <= 0x31FF:
            labels.append("ja")
        elif 0x3400 <= codepoint <= 0x9FFF or 0xF900 <= codepoint <= 0xFAFF:
            labels.append("ja" if japanese else "zh")
        else:
            labels.append(None)
    runs = []
    start = 0
    for index in range(1, len(text) + 1):
        if index == len(text) or labels[index] != labels[start]:
            runs.append((start, index, labels[start]))
            start = index
    return runs


def _segmentation_segments(text: str, language_code: str | None):
    segments = []
    for start, end, script_language in _script_runs(text, language_code):
        adapter = script_language or _segmenter_language(text[start:end], language_code)
        if adapter in _SEGMENTER_METADATA:
            method, _, quality = _SEGMENTER_METADATA[adapter]
        else:
            method, quality = "simplemma.simple_tokenizer", "baseline_or_fallback"
        segments.append(SegmentationSegment(start, end, adapter, method, quality))
    return tuple(segments)


def _fallback_gap_tokens(gap: str):
    if any(_is_unspaced_script(character) for character in gap):
        forms = _grapheme_fallback_tokens(gap)
    else:
        forms = simplemma.simple_tokenizer(gap)
    return _align_tokens(gap, forms)


def _recover_uncovered_tokens(text: str, spans: Sequence[tuple[str, int, int]], language_code: str | None):
    ordered = sorted(spans, key=lambda span: (span[1], span[2]))
    recovered = []
    cursor = 0
    gap_count = 0
    overlap_count = 0
    for _, start, end in ordered:
        if start < cursor:
            overlap_count += 1
            continue
        if start > cursor:
            gap = text[cursor:start]
            if gap.strip():
                gap_count += 1
                recovered.extend((form, cursor + left, cursor + right) for form, left, right in _fallback_gap_tokens(gap))
        if end > start:
            recovered.append((text[start:end], start, end))
            cursor = end
    if cursor < len(text):
        gap = text[cursor:]
        if gap.strip():
            gap_count += 1
            recovered.extend((form, cursor + left, cursor + right) for form, left, right in _fallback_gap_tokens(gap))
    if gap_count or overlap_count:
        warnings.warn(
            f"Token coverage recovery used fallback for {gap_count} gap(s); skipped {overlap_count} overlapping span(s).",
            RuntimeWarning,
            stacklevel=2,
        )
    return sorted(recovered, key=lambda span: (span[1], span[2]))


def _align_tokens(text: str, forms: Sequence[str]) -> list[tuple[str, int, int]]:
    """Align forms monotonically; skip unalignable forms without losing later tokens.

    Matching normalized forms is only a coordinate lookup: returned text is always
    the exact source slice. Unalignable forms have no fabricated coordinates.
    """
    aligned = []
    cursor = 0
    unmatched = 0
    for form in forms:
        if not form or form.isspace():
            continue
        match = -1
        normalized = unicodedata.normalize("NFC", form).casefold()
        for start in range(cursor, len(text)):
            if text.startswith(form, start):
                match = start
                break
            for end in range(start + 1, min(len(text), start + len(form) + 2) + 1):
                candidate = unicodedata.normalize("NFC", text[start:end]).casefold()
                if candidate == normalized:
                    match = start
                    form = text[start:end]
                    break
                if len(candidate) > len(normalized) + 1:
                    break
            if match >= 0:
                break
        if match < 0:
            unmatched += 1
            continue
        end = match + len(form)
        if aligned and match < aligned[-1][2]:
            unmatched += 1
            continue
        aligned.append((text[match:end], match, end))
        cursor = end
    if unmatched:
        warnings.warn(
            f"Skipped {unmatched} tokenizer form(s) that could not be aligned to source text.",
            RuntimeWarning,
            stacklevel=2,
        )
    return aligned


def _split_whitespace_spans(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans = []
    cursor = start
    while cursor < end:
        while cursor < end and text[cursor].isspace():
            cursor += 1
        token_start = cursor
        while cursor < end and not text[cursor].isspace():
            cursor += 1
        if token_start < cursor:
            spans.append((token_start, cursor))
    return spans


def _tokenize(text: str, language_code: str | None = None) -> list[str]:
    """Use a script-aware word segmenter, labeled grapheme fallback otherwise."""
    return [form for form, _, _ in _tokenize_with_offsets(text, language_code)]


def _grapheme_fallback_tokens(text: str) -> list[str]:
    tokens = []
    for token in simplemma.simple_tokenizer(text):
        word = []
        for character in token:
            if unicodedata.combining(character):
                if word:
                    word[-1] += character
                elif tokens:
                    tokens[-1] += character
                else:
                    word.append(character)
            elif _is_unspaced_script(character):
                if word:
                    tokens.append("".join(word))
                    word = []
                tokens.append(character)
            else:
                word.append(character)
        if word:
            tokens.append("".join(word))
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


_BLOCK_FRAGMENT_KINDS = {
    "heading", "paragraph", "list_item", "table_cell", "table_header", "quote",
    "definition_term", "definition", "caption", "preformatted_text", "generic_text",
}


def _fragment_boundaries(
    document: CanonicalDocument, source_offsets: dict[int | None, tuple[int, ...]]
) -> dict[int | None, tuple[int, ...]]:
    boundaries: dict[int | None, set[int]] = {}
    sections_by_id = {section.section_id: section.order for section in document.sections}
    for fragment in document.fragments:
        if fragment.kind not in _BLOCK_FRAGMENT_KINDS:
            continue
        section_order = sections_by_id.get(fragment.section_id)
        offsets = source_offsets.get(section_order, ())
        position = bisect_left(offsets, fragment.char_start)
        if position < len(offsets):
            boundaries.setdefault(section_order, set()).add(position)
    return {section: tuple(sorted(values)) for section, values in boundaries.items()}


def _analyze_lexical(
    section_texts: dict[int | None, str],
    language_code: str | None,
    fragment_boundaries: dict[int | None, tuple[int, ...]],
    source_offsets: dict[int | None, tuple[int, ...]],
    section_ids: dict[int | None, str],
    fragments: tuple[DocumentFragment, ...],
    max_ngram_size: int,
    page_id: str,
    document_text: str,
    tokenizer_language_code: str | None = None,
) -> tuple[
    tuple[TokenOccurrence, ...],
    tuple[SourceToken, ...],
    tuple[TermFrequency, ...],
    tuple[TermFrequency, ...],
    tuple[NgramFrequency, ...],
]:
    tokens = []
    source_tokens = []
    lemma_cache: dict[str, str] = {}
    fragment_indexes = _build_fragment_indexes(fragments)
    for section_order, text in section_texts.items():
        cursor = 0
        sentence_order = 0
        block_order = 0
        next_boundary = 0
        boundaries = fragment_boundaries.get(section_order, ())
        offsets = source_offsets.get(section_order, ())
        previous_end = 0
        for form, start, cursor in _tokenize_with_offsets(
            text, tokenizer_language_code or language_code
        ):
            while next_boundary < len(boundaries) and start >= boundaries[next_boundary]:
                block_order += 1
                sentence_order = 0
                next_boundary += 1
            if _has_sentence_boundary(text, previous_end, start):
                sentence_order += 1
            cursor = start + len(form)
            previous_end = cursor
            has_alphanumeric = any(character.isalnum() for character in form)
            has_letters = any(character.isalpha() for character in form)
            categories = [unicodedata.category(character) for character in form]
            token_kind = (
                "alphanumeric" if has_letters and any(character.isdigit() for character in form)
                else "word" if has_letters
                else "number" if has_alphanumeric
                else "currency" if "Sc" in categories
                else "punctuation" if categories and all(category.startswith("P") for category in categories)
                else "symbol"
            )
            document_start = offsets[start] if start < len(offsets) else None
            document_end = offsets[cursor - 1] + 1 if cursor and cursor <= len(offsets) else None
            fragment = _smallest_containing_fragment(
                fragment_indexes.get(section_ids.get(section_order)),
                document_start,
                document_end,
            )
            source_context = (
                document_text[max(0, document_start - 40):min(len(document_text), document_end + 40)]
                if document_start is not None and document_end is not None
                else form
            )
            source_tokens.append(SourceToken(
                f"{page_id}:token:{len(source_tokens)}",
                section_order,
                len(source_tokens),
                form,
                token_kind,
                start,
                cursor,
                document_start,
                document_end,
                section_ids.get(section_order),
                fragment.fragment_id if fragment else None,
                fragment.zone if fragment else None,
                source_context,
            ))
            if not has_alphanumeric:
                if _has_sentence_boundary(text, start, cursor):
                    sentence_order += 1
                continue
            lemma = None
            if has_letters and language_code is not None:
                lemma = lemma_cache.get(form)
                if lemma is None:
                    lemma = simplemma.lemmatize(form, language_code, low_memory=True)
                    lemma_cache[form] = lemma
            tokens.append(TokenOccurrence(
                section_order, len(tokens), form, lemma, start, cursor,
                sentence_order, block_order, token_kind, document_start, document_end,
                section_ids.get(section_order), fragment.fragment_id if fragment else None,
                fragment.zone if fragment else None,
            ))

    term_counts: Counter[tuple[int | None, str]] = Counter()
    lemma_counts: Counter[tuple[int | None, str]] = Counter()
    ngram_counts: Counter[tuple[int | None, int, str, str]] = Counter()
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
            surfaces = [word.form.casefold() for word in sentence]
            lemmas = [word.lemma.casefold() if word.lemma is not None else None for word in sentence]
            for size in range(1, max_ngram_size + 1):
                for index in range(len(sentence) - size + 1):
                    surface_phrase = " ".join(surfaces[index : index + size])
                    ngram_counts[(section_order, size, surface_phrase, "surface")] += 1
                    lemma_phrase = lemmas[index : index + size]
                    if all(term is not None for term in lemma_phrase):
                        ngram_counts[(section_order, size, " ".join(lemma_phrase), "lemma")] += 1

    return (
        tuple(tokens),
        tuple(source_tokens),
        tuple(TermFrequency(section, term, count) for (section, term), count in term_counts.items()),
        tuple(TermFrequency(section, term, count) for (section, term), count in lemma_counts.items()),
        tuple(
            NgramFrequency(section, size, term, count, representation)
            for (section, size, term, representation), count in ngram_counts.items()
        ),
    )


def _has_sentence_boundary(text: str, start: int, end: int) -> bool:
    for position in range(start, min(end, len(text))):
        character = text[position]
        if character in "!?。！？؟\n":
            return True
        if character != ".":
            continue
        previous = text[position - 1] if position else ""
        following = text[position + 1] if position + 1 < len(text) else ""
        if previous.isdigit() and following.isdigit():
            continue
        prefix = text[max(0, position - 8):position + 1].casefold()
        if re.search(r"(?:\b(?:e\.g|i\.e|u\.s|t|т)\.)$", prefix):
            continue
        if re.search(r"(?:https?://|www\.)[^\s]*$", prefix):
            continue
        return True
    return False


def _match_token_queries(
    sources: tuple[tuple[SerpSource, str], ...],
    section_texts: dict[int | None, str],
    tokens: tuple[TokenOccurrence, ...],
    language_code: str | None,
    page_id: str,
    document_text: str,
    tokenizer_language_code: str | None = None,
) -> tuple[TokenQueryMatch, ...]:
    tokens_by_section: dict[int | None, list[TokenOccurrence]] = {}
    for token in tokens:
        tokens_by_section.setdefault(token.section_order, []).append(token)
    results = []
    for source, scope in sources:
        query_forms = [
            token for token in _tokenize(
                source.query, tokenizer_language_code or language_code
            )
            if any(character.isalnum() for character in token)
        ]
        normalized_query = [token.casefold() for token in query_forms]
        normalized_lemmas = (
            [
                simplemma.lemmatize(token, language_code, low_memory=True).casefold()
                if any(character.isalpha() for character in token) else token.casefold()
                for token in query_forms
            ]
            if language_code is not None else []
        )
        exact_count = lemma_count = unordered_count = 0
        contexts = []
        unordered_contexts = []
        for section_order, section_tokens in tokens_by_section.items():
            groups: dict[tuple[int, int], list[TokenOccurrence]] = {}
            for token in section_tokens:
                groups.setdefault((token.block_order, token.sentence_order), []).append(token)
            for group_tokens in groups.values():
                forms = [token.form.casefold() for token in group_tokens]
                exact_positions = _phrase_positions(forms, normalized_query)
                exact_count += len(exact_positions)
                for index in exact_positions:
                    contexts.append(_token_query_occurrence(
                        page_id, source, "exact_token", len(contexts), section_order,
                        section_texts[section_order], document_text, group_tokens, index,
                        len(normalized_query),
                    ))
                lemmas = [
                    token.lemma.casefold() if token.lemma is not None else token.form.casefold()
                    for token in group_tokens
                ]
                for index in _phrase_positions(lemmas, normalized_lemmas):
                    lemma_count += 1
                    contexts.append(_token_query_occurrence(
                        page_id, source, "exact_lemma", len(contexts), section_order,
                        section_texts[section_order], document_text, group_tokens, index,
                        len(normalized_lemmas),
                    ))
                query_window = Counter(normalized_query)
                for index in range(len(forms) - len(normalized_query) + 1):
                    window = forms[index:index + len(normalized_query)]
                    if window != normalized_query and Counter(window) == query_window:
                        unordered_count += 1
                        unordered_contexts.append(_token_query_occurrence(
                            page_id,
                            source,
                            "unordered_token_window",
                            len(contexts) + len(unordered_contexts),
                            section_order,
                            section_texts[section_order],
                            document_text,
                            group_tokens,
                            index,
                            len(normalized_query),
                        ))
        results.append(
            TokenQueryMatch(
                source, exact_count, lemma_count, tuple(contexts),
                tuple(normalized_lemmas if language_code is not None else normalized_query),
                scope,
                unordered_count,
                tuple(unordered_contexts),
            )
        )
    return tuple(results)


def _token_query_occurrence(
    page_id: str,
    source: SerpSource,
    match_type: str,
    ordinal: int,
    section_order: int | None,
    section_text: str,
    document_text: str,
    tokens: list[TokenOccurrence],
    start: int,
    width: int,
) -> QueryOccurrence:
    matched = tokens[start:start + width]
    first, last = matched[0], matched[-1]
    document_start = first.document_char_start
    document_end = last.document_char_end
    fragment_id = first.fragment_id if all(item.fragment_id == first.fragment_id for item in matched) else None
    query_id = _query_id(source)
    sentence_id = (
        f"{first.section_id}:block:{first.block_order}:sentence:{first.sentence_order}"
    )
    return QueryOccurrence(
        section_order=section_order,
        context=_context(section_text, first.start, last.end - first.start),
        match_type=match_type,
        occurrence_id=f"{query_id}:occurrence:{ordinal}",
        query_id=query_id,
        page_id=page_id,
        section_id=first.section_id,
        fragment_id=fragment_id,
        sentence_id=sentence_id,
        token_start=first.order,
        token_end=last.order + 1,
        document_char_start=document_start,
        document_char_end=document_end,
        raw_match=document_text[document_start:document_end]
        if document_start is not None and document_end is not None else None,
    )


def _query_id(source: SerpSource) -> str:
    identity = "\x1f".join((
        source.cluster_id, " ".join(source.query.casefold().split()),
        source.geo or "", source.language or "",
    ))
    return f"query:{sha256(identity.encode('utf-8')).hexdigest()[:20]}"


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
    page_id: str,
    document_text: str,
    sources: tuple[tuple[SerpSource, str], ...],
    text_by_section: dict[int | None, list[DocumentFragment]],
    tokens: tuple[TokenOccurrence, ...],
) -> tuple[QueryMatch, ...]:
    token_spans = sorted(
        (
            (token.document_char_start, token.document_char_end, token)
            for token in tokens
            if token.document_char_start is not None and token.document_char_end is not None
        ),
        key=lambda item: item[0],
    )
    token_starts = tuple(start for start, _, _ in token_spans)
    normalized_sources = tuple(
        (source, scope, _normalize_text(source.query).casefold())
        for source, scope in sources
    )
    normalized_lines = []
    for section_order, blocks in text_by_section.items():
        for block in blocks:
            line_offset = 0
            for line in block.text.splitlines(keepends=True) or [block.text]:
                visible_line = line.rstrip("\r\n")
                text, offsets = _normalize_with_offsets(visible_line, block.char_start + line_offset)
                folded_text, folded_offsets = _casefold_with_offsets(text, offsets)
                normalized_lines.append((section_order, block, folded_text, folded_offsets))
                line_offset += len(line)

    matches = []
    for source, scope, query in normalized_sources:
        occurrences = []
        occurrence_count = 0
        if query:
            query_id = _query_id(source)
            for section_order, block, folded_text, folded_offsets in normalized_lines:
                start = 0
                while (position := folded_text.find(query, start)) >= 0:
                    end = position + len(query)
                    left_boundary = position == 0 or not _is_word_character(folded_text[position - 1])
                    right_boundary = end == len(folded_text) or not _is_word_character(folded_text[end])
                    if left_boundary and right_boundary:
                        occurrence_count += 1
                        document_start = folded_offsets[position]
                        document_end = folded_offsets[end - 1] + 1
                        token_start = bisect_left(token_starts, document_start)
                        token_end = bisect_left(token_starts, document_end)
                        matching_tokens = [
                            token
                            for _, token_document_end, token in token_spans[token_start:token_end]
                            if token_document_end <= document_end
                        ]
                        ordinal = len(occurrences)
                        first_token = matching_tokens[0] if matching_tokens else None
                        last_token = matching_tokens[-1] if matching_tokens else None
                        local_start = document_start - block.char_start
                        occurrences.append(QueryOccurrence(
                            section_order=section_order,
                            context=_context(block.text, local_start, document_end - document_start),
                            match_type="case_insensitive_surface",
                            occurrence_id=f"{query_id}:occurrence:{ordinal}",
                            query_id=query_id,
                            page_id=page_id,
                            section_id=block.section_id,
                            fragment_id=block.fragment_id,
                            sentence_id=(
                                f"{block.fragment_id}:sentence:{sum(character in '.!?。！？' for character in document_text[block.char_start:document_start])}"
                            ),
                            token_start=first_token.order if first_token else None,
                            token_end=last_token.order + 1 if last_token else None,
                            document_char_start=document_start,
                            document_char_end=document_end,
                            raw_match=document_text[document_start:document_end],
                        ))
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
