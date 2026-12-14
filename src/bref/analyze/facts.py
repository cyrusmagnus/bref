"""Extract raw, bounded candidates from local page text.

Dateparser locates locale-aware date spans using the detected page language;
values remain raw. Times, prices, quantities, and quotes also use conservative
surface patterns. This is candidate extraction, not truth verification.
"""

import re
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from dateparser.search import search_dates

from bref.analyze.document import CanonicalDocument
from bref.analyze.ingest import IngestedPage
from bref.analyze.language import LanguagePage
from bref.analyze.structure import StructurePage
from bref.analyze.text import extract_text
from bref.fetch.input import SerpSource


@dataclass(frozen=True)
class FactCandidate:
    kind: str
    text: str
    context: str
    order: int
    section_heading_order: int | None
    context_truncated: bool
    text_truncated: bool
    method: str = "surface_pattern"


@dataclass(frozen=True)
class FactsPage:
    page_id: str
    url: str
    final_url: str | None
    sources: tuple[SerpSource, ...]
    fetch_status: str
    fetch_attempts: int
    fetch_error: str | None
    ingest_error: str | None
    analysis_status: str
    candidates: tuple[FactCandidate, ...]
    extraction_errors: tuple[str, ...]
    operation_statuses: tuple[tuple[str, str], ...] = ()


_MAX_CONTEXT_LENGTH = 240
_MAX_CANDIDATE_TEXT_LENGTH = 240
_UNSIGNED_NUMBER = r"\d(?:[\d, ]*\d)?(?:[.,]\d+)?"
_NUMBER = r"[+-]?" + _UNSIGNED_NUMBER
_CURRENCY = (
    r"(?:(?:[+-]\s*)?[$€£¥₽]\s*[+-]?" + _UNSIGNED_NUMBER
    + r"|" + _NUMBER + r"\s*(?:USD|EUR|GBP|JPY|RUB|UZS|UZB|руб\.?|доллар(?:а|ов)?|евро|сум(?:а|ов)?|so['’]?m))"
)
_UNITS = (
    r"(?:kg|g|mg|lb|lbs|oz|km|cm|mm|m|mi|ft|in|°C|°F|℃|℉|мг|кг|г|см|мм|м|км|л|мл)"
)
_ENGLISH_MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_RUSSIAN_MONTH = r"(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)"
_MONTH_DATE = (
    r"(?<!\w)" + _ENGLISH_MONTH + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,\s*\d{4}|\s+\d{4})?(?!\d)"
    r"|(?<!\d)\d{1,2}\s+" + _RUSSIAN_MONTH + r"(?:\s+\d{4}(?:\s+года?)?)?(?!\d)"
)
_TIME = r"(?<!\d)(?:(?:[01]?\d|2[0-3]):[0-5]\d(?!\s?[AP]M)|(?:0?[1-9]|1[0-2]):[0-5]\d\s?[AP]M)(?!\w)"
_PATTERNS = (
    ("phone", re.compile(r"(?<!\w)\+?[\d ()-]{10,}\d(?!\w)")),
    ("price", re.compile(r"(?<!\w)" + _CURRENCY + r"(?!\w)", re.IGNORECASE)),
    ("quantity", re.compile(r"(?<!\w)" + _NUMBER + r"\s*" + _UNITS + r"(?!\w)", re.IGNORECASE)),
    ("date_time", re.compile(_MONTH_DATE + r"|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)|" + _TIME, re.IGNORECASE)),
    ("quote", re.compile(r"“[^”\n]+”|«[^»\n]+»|\"[^\"\n]+\"|‘[^’\n]+’|(?<!\w)'[^'\n]+'")),
    ("numeric", re.compile(r"(?<![\w/])[+-]?\d+(?:[.,/]\d+)*(?![\w/])")),
)


def analyze_facts(
    pages: Sequence[IngestedPage],
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage] | None = None,
    documents: Sequence[CanonicalDocument] | None = None,
) -> tuple[FactsPage, ...]:
    structures_by_id = {structure.page_id: structure for structure in structures}
    if len(structures_by_id) != len(structures):
        raise ValueError("Structure pages must have unique page IDs.")
    languages_by_id = {page.page_id: page for page in languages or ()}
    if languages is not None and (
        len(languages_by_id) != len(languages)
        or set(languages_by_id) != {page.page_id for page in pages}
    ):
        raise ValueError("Language pages must match fact pages by unique page ID.")

    documents_by_id = {document.page_id: document for document in documents or ()}
    if documents is not None and (
        len(documents_by_id) != len(documents)
        or tuple(documents_by_id) != tuple(page.page_id for page in pages)
    ):
        raise ValueError("Canonical documents must match fact pages by unique page ID and order.")

    results = []
    for page in pages:
        structure = structures_by_id.get(page.page_id)
        language = languages_by_id.get(page.page_id)
        if page.fetch_status != "success":
            status = "failed"
            candidates = ()
            errors = ()
            operation_statuses = (("surface_patterns", "unavailable"), ("locale_dates", "unavailable"))
        elif page.html is None:
            status = "unavailable"
            candidates = ()
            errors = (page.ingest_error or "Page HTML is unavailable.",)
            operation_statuses = (("surface_patterns", "unavailable"), ("locale_dates", "unavailable"))
        else:
            try:
                extracted = (
                    documents_by_id[page.page_id].extraction
                    if documents is not None
                    else extract_text(page.html)
                )
                text = extracted.text
                date_spans, date_status = (
                    _locale_date_spans(text, language.language_code)
                    if language is not None
                    else ((), "not_applicable")
                )
                candidates = _extract_candidates(text, list(extracted.ranges), list(extracted.quotes), date_spans)
                errors = ()
                status = "complete"
                operation_statuses = (("surface_patterns", "computed"), ("locale_dates", date_status))
            except (AssertionError, ValueError) as error:
                candidates = ()
                errors = (str(error),)
                status = "partial"
                operation_statuses = (("surface_patterns", "partial"), ("locale_dates", "unavailable"))

        if structure is not None and structure.extraction_errors:
            errors = (*errors, *structure.extraction_errors)
            if status == "complete":
                status = "partial"

        results.append(
            FactsPage(
                page_id=page.page_id,
                url=page.url,
                final_url=page.final_url,
                sources=page.sources,
                fetch_status=page.fetch_status,
                fetch_attempts=page.fetch_attempts,
                fetch_error=page.fetch_error,
                ingest_error=page.ingest_error,
                analysis_status=status,
                candidates=candidates,
                extraction_errors=errors,
                operation_statuses=operation_statuses,
            )
        )
    return tuple(results)


def _locale_date_spans(text: str, language_code: str | None) -> tuple[tuple[tuple[int, int], ...], str]:
    if language_code is None:
        return (), "undetermined"
    try:
        matches = search_dates(
            text,
            languages=[language_code.split("-")[0].lower()],
            settings={"STRICT_PARSING": True, "RELATIVE_BASE": datetime(2000, 1, 1)},
        ) or ()
    except (TypeError, ValueError):
        return (), "unsupported_language"

    spans = []
    cursor = 0
    for candidate, _ in matches:
        start = text.find(candidate, cursor)
        if start < 0:
            start = text.casefold().find(candidate.casefold(), cursor)
        if start >= 0:
            spans.append((start, start + len(candidate)))
            cursor = start + len(candidate)
    return tuple(spans), "computed"


def _extract_candidates(
    text: str,
    ranges: list[tuple[int, int, int | None]],
    quotes: list[tuple[int, int]],
    date_spans: Sequence[tuple[int, int]] = (),
) -> tuple[FactCandidate, ...]:
    matches: dict[tuple[int, int], str] = {span: "quote" for span in quotes}
    methods = {span: "visible_quote" for span in quotes}
    for span in date_spans:
        if span not in matches:
            matches[span] = "date_time"
            methods[span] = "locale_dateparser"
    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            span = match.span()
            if kind == "numeric" and any(
                start <= span[0] and span[1] <= end for start, end in matches
            ):
                continue
            if span not in matches:
                matches[span] = kind
                methods[span] = "surface_pattern"

    candidates = []
    range_starts = [range_start for range_start, _, _ in ranges]
    for order, ((start, end), kind) in enumerate(sorted(matches.items())):
        text_end = min(end, start + _MAX_CANDIDATE_TEXT_LENGTH) if kind == "quote" else end
        context_start = max(0, start - (_MAX_CONTEXT_LENGTH - (text_end - start)) // 2)
        context_end = min(len(text), context_start + _MAX_CONTEXT_LENGTH)
        context_start = max(0, context_end - _MAX_CONTEXT_LENGTH)
        range_index = bisect_right(range_starts, start) - 1
        section = None
        if range_index >= 0:
            _, range_end, heading = ranges[range_index]
            if start < range_end:
                section = heading
        candidates.append(
            FactCandidate(
                kind=kind,
                text=text[start:text_end],
                context=text[context_start:context_end].strip(),
                order=order,
                section_heading_order=section,
                context_truncated=context_start > 0 or context_end < len(text),
                text_truncated=text_end < end,
                method=methods[(start, end)],
            )
        )
    return tuple(candidates)
