"""Shared visible-text extraction used by page-level analysis modules."""

from bisect import bisect_right
from dataclasses import dataclass
from html.parser import HTMLParser

_IGNORED_TAGS = {"script", "style", "title", "noscript", "template"}
TEXT_BOUNDARY_TAGS = {
    "address", "article", "blockquote", "br", "button", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "td", "th", "tr", "ul", "a", "summary",
}
_HEADING_TAGS = {f"h{level}" for level in range(1, 7)}
_GENERIC_BOUNDARY_TAGS = TEXT_BOUNDARY_TAGS - {"a", "br", "button", "hr"}
_FRAGMENT_KINDS = {
    **{tag: "heading" for tag in _HEADING_TAGS},
    "a": "link_text",
    "button": "button_text",
    "pre": "preformatted_text",
    "p": "paragraph",
    "li": "list_item",
    "caption": "caption",
    "td": "table_cell",
    "th": "table_header",
    "blockquote": "quote",
    "dt": "definition_term",
    "dd": "definition",
    "summary": "details_summary",
    "figcaption": "caption",
}
TEXT_FRAGMENT_TAGS = frozenset(_FRAGMENT_KINDS)


@dataclass(frozen=True)
class TextFragment:
    kind: str
    order: int
    section_order: int | None
    text: str
    char_start: int
    char_end: int
    tag: str
    zone: str
    element_order: int | None = None


@dataclass(frozen=True)
class TextSection:
    order: int
    heading: str
    level: int
    zone: str


@dataclass
class _FragmentBuilder:
    tag: str
    kind: str
    order: int
    section_order: int | None
    start: int
    chunks: list[str]
    zone: str
    element_order: int | None = None


@dataclass(frozen=True)
class TextExtraction:
    """Visible text and offsets share one coordinate system: ``text``."""

    text: str
    ranges: tuple[tuple[int, int, int | None], ...]
    section_text: tuple[tuple[int | None, tuple[str, ...]], ...]
    paragraph_counts: tuple[tuple[int | None, int], ...]
    quotes: tuple[tuple[int, int], ...]
    sections: tuple[TextSection, ...]
    fragments: tuple[TextFragment, ...]
    line_breaks: tuple[tuple[int | None, int], ...]


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ranges: list[tuple[int, int, int | None]] = []
        self._range_zones: list[str] = []
        self.sections: dict[int | None, list[str]] = {}
        self.paragraph_counts: dict[int | None, int] = {}
        self.quotes: list[tuple[int, int]] = []
        self.fragments: list[TextFragment] = []
        self._active_fragments: list[_FragmentBuilder] = []
        self._generic_boundaries: set[int] = set()
        self._fragment_order = 0
        self._element_orders: dict[str, int] = {}
        self._section_headings: dict[int, TextSection] = {}
        self._zone_stack: list[tuple[str, str]] = []
        self._line_breaks: list[tuple[int | None, int]] = []
        self._quote_starts: list[tuple[str, int]] = []
        self._section: int | None = None
        self._heading_count = 0
        self._paragraph: list[str] | None = None
        self._ignored_depth = 0
        self._length = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored_depth:
            if tag in _IGNORED_TAGS:
                self._ignored_depth += 1
            return
        zone = classify_content_zone(tag, dict(attrs))
        if zone is not None:
            self._zone_stack.append((tag, zone))
        if tag in _IGNORED_TAGS:
            self._ignored_depth = 1
            return
        if tag in _HEADING_TAGS:
            self._section = self._heading_count
            self._heading_count += 1
        if tag == "br":
            self._line_breaks.append((self._section, sum(map(len, self.sections.get(self._section, ())))))
            self._boundary("\n")
        elif tag in TEXT_BOUNDARY_TAGS:
            self._boundary()
        if tag in _GENERIC_BOUNDARY_TAGS:
            self._generic_boundaries.add(self._length)
        if tag in _FRAGMENT_KINDS:
            element_order = self._element_orders.get(tag, 0)
            self._element_orders[tag] = element_order + 1
            self._active_fragments.append(
                _FragmentBuilder(
                    tag,
                    _FRAGMENT_KINDS[tag],
                    self._fragment_order,
                    self._section,
                    self._length,
                    [],
                    self._zone_stack[-1][1] if self._zone_stack else "unknown",
                    element_order,
                )
            )
            self._fragment_order += 1
        if tag == "p":
            self._paragraph = []
        if tag in {"q", "blockquote"}:
            self._quote_starts.append((tag, self._length))

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_depth:
            if tag in _IGNORED_TAGS:
                self._ignored_depth -= 1
            return
        if tag in _FRAGMENT_KINDS:
            self._finish_fragment(tag)
        if tag in {"q", "blockquote"}:
            for index in range(len(self._quote_starts) - 1, -1, -1):
                quote_tag, start = self._quote_starts[index]
                if quote_tag == tag:
                    del self._quote_starts[index]
                    end = self._length
                    while start < end and self._char_at(start).isspace():
                        start += 1
                    while start < end and self._char_at(end - 1).isspace():
                        end -= 1
                    if start < end:
                        self.quotes.append((start, end))
                    break
        if tag == "p" and self._paragraph is not None:
            if "".join(self._paragraph).strip():
                self.paragraph_counts[self._section] = self.paragraph_counts.get(self._section, 0) + 1
            self._paragraph = None
        if tag in _GENERIC_BOUNDARY_TAGS:
            self._generic_boundaries.add(self._length)
        if tag in TEXT_BOUNDARY_TAGS:
            self._boundary()
        for index in range(len(self._zone_stack) - 1, -1, -1):
            if self._zone_stack[index][0] == tag:
                del self._zone_stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._ignored_depth or not data:
            return
        self.parts.append(data)
        for fragment in self._active_fragments:
            fragment.chunks.append(data)
        self.ranges.append((self._length, self._length + len(data), self._section))
        self._range_zones.append(self._zone_stack[-1][1] if self._zone_stack else "unknown")
        self.sections.setdefault(self._section, []).append(data)
        if self._paragraph is not None:
            self._paragraph.append(data)
        self._length += len(data)

    def finish(self) -> TextExtraction:
        while self._active_fragments:
            self._finish_fragment(self._active_fragments[-1].tag)
        if self._paragraph is not None and "".join(self._paragraph).strip():
            self.paragraph_counts[self._section] = self.paragraph_counts.get(self._section, 0) + 1
        text = "".join(self.parts).rstrip()
        self._add_uncovered_fragments(text)
        self.fragments.sort(key=lambda fragment: (fragment.char_start, fragment.order))
        self.fragments = [
            TextFragment(
                fragment.kind, order, fragment.section_order, fragment.text,
                fragment.char_start, fragment.char_end, fragment.tag, fragment.zone,
                fragment.element_order,
            )
            for order, fragment in enumerate(self.fragments)
        ]
        ranges = tuple(
            (start, min(end, len(text)), section)
            for start, end, section in self.ranges
            if start < len(text)
        )
        return TextExtraction(
            text=text,
            ranges=ranges,
            section_text=tuple((key, tuple(value)) for key, value in self.sections.items()),
            paragraph_counts=tuple(self.paragraph_counts.items()),
            quotes=tuple(self.quotes),
            sections=tuple(self._section_headings[key] for key in sorted(self._section_headings)),
            fragments=tuple(self.fragments),
            line_breaks=tuple(self._line_breaks),
        )

    def _boundary(self, separator: str = " ") -> None:
        if self.parts and (separator == "\n" or not self.parts[-1][-1:].isspace()):
            self.parts.append(separator)
            for fragment in self._active_fragments:
                fragment.chunks.append(separator)
            self.ranges.append((self._length, self._length + len(separator), self._section))
            self._range_zones.append(self._zone_stack[-1][1] if self._zone_stack else "unknown")
            self.sections.setdefault(self._section, []).append(separator)
            if self._paragraph is not None:
                self._paragraph.append(separator)
            self._length += len(separator)

    def _add_uncovered_fragments(self, text: str) -> None:
        covered = bytearray(len(text))
        for fragment in self.fragments:
            covered[fragment.char_start:fragment.char_end] = b"\x01" * (fragment.char_end - fragment.char_start)

        order = self._fragment_order
        cursor = 0
        while cursor < len(text):
            if covered[cursor]:
                cursor += 1
                continue
            start = cursor
            while (
                cursor < len(text)
                and not covered[cursor]
                and (cursor == start or cursor not in self._generic_boundaries)
            ):
                cursor += 1
            raw = text[start:cursor]
            leading = len(raw) - len(raw.lstrip())
            value = raw.strip()
            if not value:
                continue
            char_start = start + leading
            char_end = char_start + len(value)
            range_index = bisect_right([item[0] for item in self.ranges], char_start) - 1
            zone = self._range_zones[range_index] if range_index >= 0 else "unknown"
            section_order = self.ranges[range_index][2] if range_index >= 0 else None
            self.fragments.append(
                TextFragment(
                    "generic_text", order, section_order, value, char_start,
                    char_end, "#text", zone, None,
                )
            )
            order += 1

    def _finish_fragment(self, tag: str) -> None:
        for index in range(len(self._active_fragments) - 1, -1, -1):
            if self._active_fragments[index].tag != tag:
                continue
            closing = self._active_fragments[index:]
            del self._active_fragments[index:]
            for fragment in reversed(closing):
                raw_text = "".join(fragment.chunks)
                leading = len(raw_text) - len(raw_text.lstrip())
                text = raw_text.strip()
                if not text:
                    continue
                start = fragment.start + leading
                end = start + len(text)
                self.fragments.append(
                    TextFragment(fragment.kind, fragment.order, fragment.section_order,
                                 text, start, end, fragment.tag, fragment.zone, fragment.element_order)
                )
                if fragment.kind == "heading" and fragment.section_order is not None:
                    self._section_headings[fragment.section_order] = TextSection(
                        fragment.section_order, text, int(fragment.tag[1]), fragment.zone
                    )
            return

    def _char_at(self, offset: int) -> str:
        starts = [start for start, _, _ in self.ranges]
        index = bisect_right(starts, offset) - 1
        start, end, _ = self.ranges[index]
        if offset >= end:
            raise IndexError(offset)
        return self.parts[index][offset - start]


def classify_content_zone(tag: str, attributes: dict[str, str | None]) -> str | None:
    role = (attributes.get("role") or "").casefold()
    descriptor = " ".join(
        (attributes.get(name) or "").casefold()
        for name in ("class", "id", "aria-label", "itemtype")
    )
    if tag == "dialog" or role == "dialog":
        return "modal"
    if "breadcrumb" in descriptor:
        return "breadcrumb"
    if tag == "main" or role == "main":
        return "main"
    if tag == "nav" or role == "navigation":
        return "navigation"
    if tag == "header" or role == "banner":
        return "header"
    if tag == "footer" or role == "contentinfo":
        return "footer"
    if tag == "aside" or role == "complementary":
        return "sidebar"
    return None


def extract_text(html: str) -> TextExtraction:
    """Extract visible text with block/control separators and stable offsets."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return parser.finish()
