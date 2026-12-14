"""Extract raw, bounded candidates from local page text.

Dateparser locates locale-aware date spans using the detected page language;
values remain raw. Times, prices, quantities, and quotes also use conservative
surface patterns. This is candidate extraction, not truth verification.
"""

import re
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from dateparser.search import search_dates

from bref.analyze.document import CanonicalDocument, build_document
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
    candidate_id: str | None = None
    section_id: str | None = None
    fragment_id: str | None = None
    zone: str | None = None
    document_char_start: int | None = None
    document_char_end: int | None = None
    offset_basis: str = "canonical_document_text_unicode_codepoints"
    normalized_value: str | None = None
    currency: str | None = None
    unit: str | None = None
    normalization_status: str = "not_applicable"
    ambiguous: bool = False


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
_NUMBER_CURRENCY_CODES = (
    "AED|AFN|ALL|AMD|ANG|AOA|ARS|AUD|AWG|AZN|BAM|BBD|BDT|BGN|BHD|BIF|BMD|BND|BOB|BRL|BSD|BTN|BWP|BYN|BZD|CAD|CDF|CHF|CLP|CNY|COP|CRC|CUP|CVE|CZK|DJF|DKK|DOP|DZD|EGP|ERN|ETB|EUR|FJD|FKP|GBP|GEL|GHS|GIP|GMD|GNF|GTQ|GYD|HKD|HNL|HTG|HUF|IDR|ILS|INR|IQD|IRR|ISK|JMD|JOD|JPY|KES|KGS|KHR|KMF|KPW|KRW|KWD|KYD|KZT|LAK|LBP|LKR|LRD|LSL|LYD|MAD|MDL|MGA|MKD|MMK|MNT|MOP|MRU|MUR|MVR|MWK|MXN|MYR|MZN|NAD|NGN|NIO|NOK|NPR|NZD|OMR|PAB|PEN|PGK|PHP|PKR|PLN|QAR|RON|RSD|RUB|RWF|SAR|SBD|SCR|SDG|SEK|SGD|SHP|SLE|SLL|SOS|SRD|SSP|STN|SYP|SZL|THB|TJS|TMT|TND|TOP|TRY|TTD|TWD|TZS|UAH|UGX|USD|UYU|UZS|VES|VND|VUV|WST|XAF|XCD|XOF|XPF|YER|ZAR|ZMW|ZWL"
)
_CURRENCY_SYMBOLS = r"[$€£¥₽₸₹₩₺₫]|د\.إ|﷼"
_GROUPED_NUMBER = r"(?:\d{1,3}(?:[ \u00a0\u202f\u066c]\d{3})+|\d{1,3}(?:[.,]\d{3})+|\d+)"
_UNSIGNED_NUMBER = _GROUPED_NUMBER + r"(?:[.,\u066b]\d+)?"
_NUMBER = r"[+-]?" + _UNSIGNED_NUMBER
_MULTIPLIER = r"(?:тыс\.?|млн\.?|млрд\.?|thousand|million|billion)"
_CURRENCY_WORDS = r"руб\.?|рублей|рубля|доллар(?:а|ов)?|евро|сум(?:а|ов)?|so['’]?m"
_CURRENCY = (
    r"(?:(?:[+-]\s*)?(?:" + _CURRENCY_SYMBOLS + r")\s*" + _NUMBER
    + r"(?:\s*" + _MULTIPLIER + r")?"
    + r"|" + _NUMBER + r"(?:\s*" + _MULTIPLIER + r")?\s*(?:" + _CURRENCY_SYMBOLS + r")"
    + r"|" + _NUMBER + r"(?:\s*" + _MULTIPLIER + r")?\s*(?:"
    + _NUMBER_CURRENCY_CODES + r"|" + _CURRENCY_WORDS + r"))"
)
_UNITS = (
    r"(?:kg|g|mg|lb|lbs|oz|km|cm|mm|m|mi|ft|in|°C|°F|℃|℉|мг|кг|г|см|мм|м|км|л|мл)"
)
_DURATION_UNITS = (
    r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|"
    r"секунд(?:а|ы)?|минут(?:а|ы)?|час(?:а|ов)?|день|дня|дней|недел(?:я|и)|"
    r"месяц(?:а|ев)?|год(?:а|ов)?|лет)"
)
_RANGE_NUMBER = (
    r"(?<!\w)(?P<currency_symbol>(?:" + _CURRENCY_SYMBOLS + r")\s*)?"
    r"(?P<range_start>" + _UNSIGNED_NUMBER + r")\s*(?:[-–—]|\bto\b|\bдо\b)\s*"
    r"(?P<range_end>" + _UNSIGNED_NUMBER + r")"
    r"(?P<range_suffix>\s*(?:" + _NUMBER_CURRENCY_CODES + r"|" + _CURRENCY_WORDS + r"|%|％|" + _UNITS + r"|"
    + _DURATION_UNITS + r"))?(?!\w)"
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
    ("date_time", re.compile(_MONTH_DATE + r"|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)|" + _TIME, re.IGNORECASE)),
    ("numeric_range", re.compile(_RANGE_NUMBER, re.IGNORECASE)),
    ("price", re.compile(r"(?<!\w)" + _CURRENCY + r"(?!\w)", re.IGNORECASE)),
    ("percentage", re.compile(r"(?<!\w)" + _NUMBER + r"\s*[%％](?!\w)")),
    ("duration", re.compile(r"(?<!\w)" + _NUMBER + r"\s*" + _DURATION_UNITS + r"(?!\w)", re.IGNORECASE)),
    ("quantity", re.compile(r"(?<!\w)" + _NUMBER + r"\s*" + _UNITS + r"(?!\w)", re.IGNORECASE)),
    ("quote", re.compile(r"“[^”\n]+”|«[^»\n]+»|\"[^\"\n]+\"|‘[^’\n]+’|(?<!\w)'[^'\n]+'")),
    ("numeric", re.compile(r"(?<![\w/])" + _NUMBER + r"(?:/\d+)*(?![\w/])")),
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
                document = documents_by_id.get(page.page_id) or build_document(page, extracted)
                candidates = _link_candidates(page.page_id, candidates, document)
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
        match = re.search(re.escape(candidate), text[cursor:], flags=re.IGNORECASE)
        if match:
            start = cursor + match.start()
            spans.append((start, start + len(match.group())))
            cursor = start + len(match.group())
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
            if any(
                span[0] < existing_end and existing_start < span[1]
                for existing_start, existing_end in matches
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
        normalized_value, currency, unit, normalization_status, ambiguous = (
            _normalized_fact_value(kind, text[start:end])
        )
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
                document_char_start=start,
                document_char_end=end,
                normalized_value=normalized_value,
                currency=currency,
                unit=unit,
                normalization_status=normalization_status,
                ambiguous=ambiguous,
            )
        )
    return tuple(candidates)


def _normalized_fact_value(
    kind: str, raw_value: str
) -> tuple[str | None, str | None, str | None, str, bool]:
    if kind == "numeric_range":
        match = re.fullmatch(_RANGE_NUMBER, raw_value.strip(), re.IGNORECASE)
        if match is None:
            return None, None, None, "unparsed", False
        start, start_ambiguous = _normalize_number(match.group("range_start"))
        end, end_ambiguous = _normalize_number(match.group("range_end"))
        suffix = (match.group("range_suffix") or "").strip()
        symbol = (match.group("currency_symbol") or "").strip()
        currency = _currency_code(suffix) or _currency_symbol(symbol)
        currency_ambiguous = symbol in {"$", "¥"}
        unit = _canonical_unit(suffix)
        number_ambiguous = start_ambiguous or end_ambiguous
        ambiguous = number_ambiguous or currency_ambiguous
        value = f"{start}..{end}" if start is not None and end is not None and not number_ambiguous else None
        status = "ambiguous" if number_ambiguous else "partial" if currency_ambiguous else "normalized"
        return value, currency, unit, status, ambiguous
    if kind == "date_time":
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_value):
            try:
                return date.fromisoformat(raw_value).isoformat(), None, None, "normalized", False
            except ValueError:
                return None, None, None, "invalid", False
        ambiguous_numeric_date = re.fullmatch(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", raw_value)
        if ambiguous_numeric_date:
            return None, None, None, "ambiguous", True
        return None, None, None, "not_normalized", False
    if kind not in {"numeric", "price", "percentage", "quantity", "duration"}:
        return None, None, None, "not_applicable", False
    if kind == "numeric" and "/" in raw_value:
        return None, None, None, "ambiguous", True

    number_match = re.search(_NUMBER, raw_value)
    if number_match is None:
        return None, None, None, "unparsed", False
    normalized_value, number_ambiguous = _normalize_number(number_match.group())
    multiplier = re.search(r"\s*(тыс\.?|млн\.?|млрд\.?|thousand|million|billion)(?=$|[\s])", raw_value[number_match.end():], re.IGNORECASE)
    if normalized_value is not None and multiplier is not None:
        scale = {
            "тыс": 1000, "тыс.": 1000, "thousand": 1000,
            "млн": 1000000, "млн.": 1000000, "million": 1000000,
            "млрд": 1000000000, "млрд.": 1000000000, "billion": 1000000000,
        }[multiplier.group(1).casefold()]
        normalized_value = format(Decimal(normalized_value) * scale, "f").rstrip("0").rstrip(".")

    currency = _currency_code(raw_value) or _currency_symbol(raw_value)
    currency_ambiguous = currency is None and ("$" in raw_value or "¥" in raw_value)
    unit = _canonical_unit(raw_value)
    if kind == "percentage":
        unit = "%"
    ambiguous = number_ambiguous or currency_ambiguous
    status = "ambiguous" if number_ambiguous else "partial" if currency_ambiguous else "normalized"
    return (None if number_ambiguous else normalized_value), currency, unit, status, ambiguous


def _currency_code(value: str) -> str | None:
    # ISO-4217 codes accepted only in a candidate that already contains a number.
    iso_codes = frozenset(re.findall(r"[A-Z]{3}", "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL"))
    codes = re.findall(r"\b[A-Z]{3}\b", value.upper()) if re.search(r"\d", value) else []
    recognized = next((code for code in codes if code in iso_codes), None)
    if recognized:
        return recognized
    if re.search(r"\b(?:so['’]?m|сум(?:а|ов)?)\b", value, re.IGNORECASE):
        return "UZS"
    if re.search(r"\bевро\b", value, re.IGNORECASE):
        return "EUR"
    if re.search(r"\bруб(?:\.|ля|лей)?\b", value, re.IGNORECASE):
        return "RUB"
    return None


def _currency_symbol(value: str) -> str | None:
    for symbol, code in (("€", "EUR"), ("£", "GBP"), ("₽", "RUB"), ("₸", "KZT"), ("₹", "INR"), ("₩", "KRW"), ("₺", "TRY"), ("د.إ", "AED"), ("﷼", "SAR"), ("₫", "VND")):
        if symbol in value:
            return code
    return None


def _canonical_unit(value: str) -> str | None:
    unit_match = re.search(
        r"(?<!\w)(?:" + _UNITS + r"|" + _DURATION_UNITS + r")$",
        value.strip(),
        re.IGNORECASE,
    )
    if unit_match is None:
        return "%" if "%" in value or "％" in value else None
    unit = unit_match.group().casefold()
    return {
        "hour": "h", "hours": "h", "hr": "h", "hrs": "h",
        "minute": "min", "minutes": "min", "min": "min", "mins": "min",
        "second": "s", "seconds": "s", "sec": "s", "secs": "s",
        "day": "d", "days": "d", "week": "week", "weeks": "week",
        "год": "year", "года": "year", "лет": "year",
        "час": "h", "часа": "h", "часов": "h",
        "минут": "min", "минута": "min", "минуты": "min",
        "секунд": "s", "секунда": "s", "секунды": "s",
        "день": "d", "дня": "d", "дней": "d",
    }.get(unit, unit)


def _normalize_number(raw_value: str) -> tuple[str | None, bool]:
    value = raw_value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    value = value.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace("٬", ",").replace("٫", ".")
    comma, period = value.rfind(","), value.rfind(".")
    ambiguous = False
    if comma >= 0 and period >= 0:
        decimal_separator = "," if comma > period else "."
        grouping_separator = "." if decimal_separator == "," else ","
        value = value.replace(grouping_separator, "").replace(decimal_separator, ".")
    elif comma >= 0 or period >= 0:
        separator = "," if comma >= 0 else "."
        left, right = value.rsplit(separator, 1)
        if len(right) == 3 and left.lstrip("+-").isdigit():
            return None, True
        value = left + "." + right
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None, True
    normalized = format(number, "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return normalized, ambiguous


def _link_candidates(
    page_id: str,
    candidates: tuple[FactCandidate, ...],
    document: CanonicalDocument,
) -> tuple[FactCandidate, ...]:
    sections = {section.order: section for section in document.sections}
    linked = []
    for candidate in candidates:
        start, end = candidate.document_char_start, candidate.document_char_end
        fragments = [
            fragment for fragment in document.fragments
            if start is not None and end is not None
            and fragment.char_start <= start and end <= fragment.char_end
        ]
        fragment = min(
            fragments,
            key=lambda item: item.char_end - item.char_start,
            default=None,
        )
        section = sections.get(candidate.section_heading_order)
        linked.append(replace(
            candidate,
            candidate_id=f"{page_id}:fact:{candidate.order}",
            section_id=section.section_id if section is not None else None,
            fragment_id=fragment.fragment_id if fragment is not None else None,
            zone=fragment.zone if fragment is not None else section.zone if section else None,
        ))
    return tuple(linked)
