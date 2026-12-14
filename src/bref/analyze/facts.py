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
from html.parser import HTMLParser

from dateparser.search import search_dates

from bref.analyze.ingest import IngestedPage
from bref.analyze.language import LanguagePage
from bref.analyze.structure import StructurePage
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
_IGNORED_TAGS = {"script", "style", "title"}
_BLOCK_TAGS = {
    "address", "article", "blockquote", "br", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "td", "th", "tr", "ul",
}
_UNSIGNED_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_NUMBER = r"[+-]?" + _UNSIGNED_NUMBER
_CURRENCY = (
    r"(?:(?:[+-]\s*)?[$€£¥₽]\s*[+-]?" + _UNSIGNED_NUMBER
    + r"|" + _NUMBER + r"\s*(?:USD|EUR|GBP|JPY|RUB|руб\.?|доллар(?:а|ов)?|евро))"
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
    ("price", re.compile(r"(?<!\w)" + _CURRENCY + r"(?!\w)", re.IGNORECASE)),
    ("quantity", re.compile(r"(?<!\w)" + _NUMBER + r"\s*" + _UNITS + r"(?!\w)", re.IGNORECASE)),
    ("date_time", re.compile(_MONTH_DATE + r"|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)|" + _TIME, re.IGNORECASE)),
    ("quote", re.compile(r"“[^”\n]+”|«[^»\n]+»|\"[^\"\n]+\"|‘[^’\n]+’|(?<!\w)'[^'\n]+'")),
    ("numeric", re.compile(r"(?<![\w/])[+-]?\d+(?:[.,/]\d+)*(?![\w/])")),
)


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ranges: list[tuple[int, int, int | None]] = []
        self._range_starts: list[int] = []
        self.quotes: list[tuple[int, int]] = []
        self._quote_starts: list[tuple[str, int]] = []
        self.current_section: int | None = None
        self._heading_count = 0
        self._ignored_tag: str | None = None
        self._length = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored_tag is not None:
            return
        if tag in _IGNORED_TAGS:
            self._ignored_tag = tag
            return
        if tag in _BLOCK_TAGS:
            self._append(" ")
        if tag in {"q", "blockquote"}:
            self._quote_starts.append((tag, self._length))
        if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self.current_section = self._heading_count
            self._heading_count += 1

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_tag is not None:
            if tag == self._ignored_tag:
                self._ignored_tag = None
            return
        for index in range(len(self._quote_starts) - 1, -1, -1):
            quote_tag, start = self._quote_starts[index]
            if quote_tag == tag:
                del self._quote_starts[index]
                end = self._length
                while start < end and self._text_character(start).isspace():
                    start += 1
                while start < end and self._text_character(end - 1).isspace():
                    end -= 1
                if start < end:
                    self.quotes.append((start, end))
                break
        if tag in _BLOCK_TAGS:
            self._append(" ")

    def handle_data(self, data: str) -> None:
        if self._ignored_tag is None:
            self._append(data)

    def _append(self, text: str) -> None:
        if not text:
            return
        start = self._length
        self.parts.append(text)
        self._length += len(text)
        self.ranges.append((start, self._length, self.current_section))
        self._range_starts.append(start)

    def _text_character(self, offset: int) -> str:
        index = bisect_right(self._range_starts, offset) - 1
        start, _, _ = self.ranges[index]
        return self.parts[index][offset - start]


def analyze_facts(
    pages: Sequence[IngestedPage],
    structures: Sequence[StructurePage],
    languages: Sequence[LanguagePage] | None = None,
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
            parser = _VisibleTextParser()
            try:
                parser.feed(page.html)
                parser.close()
                text = "".join(parser.parts)
                date_spans, date_status = (
                    _locale_date_spans(text, language.language_code)
                    if language is not None
                    else ((), "not_applicable")
                )
                candidates = _extract_candidates(text, parser.ranges, parser.quotes, date_spans)
                errors = ()
                status = "partial"
                operation_statuses = (("surface_patterns", "computed"), ("locale_dates", date_status))
            except (AssertionError, ValueError) as error:
                candidates = ()
                errors = (str(error),)
                status = "partial"
                operation_statuses = (("surface_patterns", "partial"), ("locale_dates", "unavailable"))

        if structure is not None and structure.extraction_errors and status == "partial":
            errors = (*errors, *structure.extraction_errors)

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
