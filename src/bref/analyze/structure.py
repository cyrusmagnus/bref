import json
from dataclasses import dataclass, field
from html.parser import HTMLParser
from types import MappingProxyType

from bref.analyze.ingest import IngestedPage
from bref.analyze.text import TEXT_BOUNDARY_TAGS
from bref.fetch.input import SerpSource


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    children: tuple["Heading", ...]


@dataclass(frozen=True)
class Link:
    href: str
    text: str


@dataclass(frozen=True)
class BlockObservation:
    kind: str
    order: int
    section_heading_order: int | None


@dataclass(frozen=True)
class StructuredData:
    format: str
    order: int
    data: object


@dataclass(frozen=True)
class Control:
    tag: str
    attributes: tuple[tuple[str, str | None], ...]
    labels: tuple[str, ...]


@dataclass(frozen=True)
class StructurePage:
    page_id: str
    url: str
    final_url: str | None
    sources: tuple[SerpSource, ...]
    fetch_status: str
    fetch_attempts: int
    fetch_error: str | None
    ingest_error: str | None
    title: str | None
    declared_language: str | None
    headings: tuple[Heading, ...]
    block_counts: tuple[tuple[str, int], ...]
    blocks: tuple[BlockObservation, ...]
    links: tuple[Link, ...]
    structured_data: tuple[StructuredData, ...]
    controls: tuple[Control, ...]
    extraction_errors: tuple[str, ...]
    meta_description: str | None = None


@dataclass
class _HeadingBuilder:
    level: int
    text: str = ""
    children: list["_HeadingBuilder"] = field(default_factory=list)


@dataclass
class _LinkBuilder:
    href: str
    text: list[str] = field(default_factory=list)


@dataclass
class _ControlBuilder:
    tag: str
    attributes: dict[str, str | None]
    text: list[str] = field(default_factory=list)


@dataclass
class _LabelBuilder:
    tag: str
    target_id: str | None
    text: list[str] = field(default_factory=list)
    control_indexes: list[int] = field(default_factory=list)


@dataclass
class _IdTextBuilder:
    tag: str
    element_id: str
    text: list[str] = field(default_factory=list)


@dataclass
class _MarkupBuilder:
    format: str
    tag: str
    order: int
    attributes: dict[str, str | None]
    text: list[str] = field(default_factory=list)


@dataclass
class _JsonLdBuilder:
    order: int
    text: list[str] = field(default_factory=list)


_VOID_ELEMENTS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_CONTROL_ATTRIBUTES = {
    "id",
    "name",
    "type",
    "value",
    "placeholder",
    "aria-label",
    "aria-labelledby",
    "role",
    "title",
    "action",
    "method",
    "disabled",
    "required",
    "checked",
    "multiple",
}
_CONTROL_TAGS = {"form", "button", "input", "select", "textarea"}
_BLOCK_KINDS = {
    "p": "paragraph",
    "ul": "unordered-list",
    "ol": "ordered-list",
    "table": "table",
    "blockquote": "blockquote",
    "figure": "figure",
    "img": "image",
    "video": "video",
    "audio": "audio",
    "iframe": "iframe",
}


class _StructureParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str | None = None
        self.meta_description: str | None = None
        self.declared_language: str | None = None
        self.headings: list[_HeadingBuilder] = []
        self.links: list[Link] = []
        self.controls: list[_ControlBuilder] = []
        self.blocks: list[BlockObservation] = []
        self._heading_count = 0
        self.structured_data: list[StructuredData] = []
        self.extraction_errors: list[str] = []
        self._structured_order = 0
        self._markup_stack: list[_MarkupBuilder] = []
        self._active_jsonld: _JsonLdBuilder | None = None
        self._label_stack: list[_LabelBuilder] = []
        self._labels_by_id: dict[str, list[str]] = {}
        self._nested_labels: dict[int, list[str]] = {}
        self._id_text: dict[str, str] = {}
        self._id_stack: list[_IdTextBuilder] = []
        self._button_stack: list[int] = []
        self._heading_stack: list[_HeadingBuilder] = []
        self._active_heading: _HeadingBuilder | None = None
        self._active_link: _LinkBuilder | None = None
        self._raw_text_tag: str | None = None
        self._title_chunks: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in TEXT_BOUNDARY_TAGS:
            self._append_text_boundary()
        attributes = dict(attrs)
        if tag in {"script", "style"}:
            self._raw_text_tag = tag
        if tag == "html" and attributes.get("lang"):
            self.declared_language = attributes["lang"]
        elif tag == "title":
            self._title_chunks = []
        elif tag == "meta" and self.meta_description is None:
            name = (attributes.get("name") or attributes.get("property") or "").casefold()
            if name in {"description", "og:description"} and attributes.get("content"):
                self.meta_description = _normalize_text(attributes["content"])
        elif tag == "a" and attributes.get("href") is not None:
            self._finish_link()
            self._active_link = _LinkBuilder(attributes["href"])
        elif len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self._finish_heading()
            self._active_heading = self._add_heading(int(tag[1]))

        self._start_structured_observations(tag, attributes)
        if tag in _BLOCK_KINDS:
            self.blocks.append(
                BlockObservation(
                    _BLOCK_KINDS[tag],
                    len(self.blocks),
                    self._heading_count - 1 if self._heading_count else None,
                )
            )
        if tag == "label":
            self._label_stack.append(_LabelBuilder(tag, attributes.get("for")))
        if tag in _CONTROL_TAGS:
            index = len(self.controls)
            self.controls.append(_ControlBuilder(tag, attributes))
            for label in self._label_stack:
                label.control_indexes.append(index)
            if tag == "button":
                self._button_stack.append(index)
        element_id = attributes.get("id")
        if element_id and tag not in _VOID_ELEMENTS:
            self._id_stack.append(_IdTextBuilder(tag, element_id))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._title_chunks is not None:
            title = _normalize_text("".join(self._title_chunks))
            if self.title is None and title:
                self.title = title
            self._title_chunks = None
        elif tag == "a":
            self._finish_link()
        elif len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self._finish_heading()
        if tag == "script":
            self._finish_jsonld()
        if tag == self._raw_text_tag:
            self._raw_text_tag = None
        self._finish_markup(tag)
        if tag == "label":
            self._finish_label(tag)
        if tag == "button":
            self._finish_button()
        self._finish_id_captures(tag)
        if tag in TEXT_BOUNDARY_TAGS:
            self._append_text_boundary()

    def handle_data(self, data: str) -> None:
        if self._active_jsonld is not None:
            self._active_jsonld.text.append(data)
        if self._raw_text_tag is not None:
            return
        if self._title_chunks is not None:
            self._title_chunks.append(data)
        if self._active_heading is not None:
            self._active_heading.text += data
        if self._active_link is not None:
            self._active_link.text.append(data)
        for control_index in self._button_stack:
            self.controls[control_index].text.append(data)
        for label in self._label_stack:
            label.text.append(data)
        for element in self._id_stack:
            element.text.append(data)
        for element in self._markup_stack:
            element.text.append(data)

    def finish(self) -> None:
        self._finish_heading()
        self._finish_link()
        self._finish_jsonld()
        while self._markup_stack:
            self._store_markup(self._markup_stack.pop())
        while self._label_stack:
            self._finish_label(self._label_stack[-1].tag)
        while self._button_stack:
            self._finish_button()
        for element in reversed(self._id_stack):
            self._store_id_text(element)
        self._id_stack.clear()
        if self._title_chunks is not None:
            title = _normalize_text("".join(self._title_chunks))
            if self.title is None and title:
                self.title = title
            self._title_chunks = None

    def _append_text_boundary(self) -> None:
        if self._active_heading is not None and self._active_heading.text and not self._active_heading.text[-1].isspace():
            self._active_heading.text += " "
        captures = []
        if self._title_chunks is not None:
            captures.append(self._title_chunks)
        if self._active_link is not None:
            captures.append(self._active_link.text)
        captures.extend(self.controls[index].text for index in self._button_stack)
        captures.extend(label.text for label in self._label_stack)
        captures.extend(element.text for element in self._id_stack)
        captures.extend(element.text for element in self._markup_stack)
        for chunks in captures:
            if chunks and chunks[-1] and not chunks[-1][-1].isspace():
                chunks.append(" ")

    def _add_heading(self, level: int) -> _HeadingBuilder:
        while self._heading_stack and self._heading_stack[-1].level >= level:
            self._heading_stack.pop()
        node = _HeadingBuilder(level)
        if self._heading_stack:
            self._heading_stack[-1].children.append(node)
        else:
            self.headings.append(node)
        self._heading_stack.append(node)
        self._heading_count += 1
        return node

    def _finish_heading(self) -> None:
        self._active_heading = None

    def _finish_link(self) -> None:
        if self._active_link is not None:
            text = _normalize_text("".join(self._active_link.text))
            self.links.append(Link(self._active_link.href, text))
            self._active_link = None

    def _finish_label(self, tag: str) -> None:
        for index in range(len(self._label_stack) - 1, -1, -1):
            if self._label_stack[index].tag == tag:
                label = self._label_stack.pop(index)
                text = _normalize_text("".join(label.text))
                if text and label.target_id:
                    self._labels_by_id.setdefault(label.target_id, []).append(text)
                if text:
                    for control_index in label.control_indexes:
                        self._nested_labels.setdefault(control_index, []).append(text)
                return

    def _finish_button(self) -> None:
        if self._button_stack:
            self._button_stack.pop()

    def _finish_id_captures(self, tag: str) -> None:
        for index in range(len(self._id_stack) - 1, -1, -1):
            if self._id_stack[index].tag == tag:
                closing = self._id_stack[index:]
                del self._id_stack[index:]
                for element in reversed(closing):
                    self._store_id_text(element)
                return

    def _store_id_text(self, element: _IdTextBuilder) -> None:
        text = _normalize_text("".join(element.text))
        if text:
            self._id_text.setdefault(element.element_id, text)

    def _next_structured_order(self) -> int:
        order = self._structured_order
        self._structured_order += 1
        return order

    def _start_structured_observations(
        self, tag: str, attributes: dict[str, str | None]
    ) -> None:
        script_type = (attributes.get("type") or "").split(";", 1)[0].strip().lower()
        if tag == "script" and script_type == "application/ld+json":
            self._finish_jsonld()
            self._active_jsonld = _JsonLdBuilder(self._next_structured_order())

        microdata = {"itemscope", "itemtype", "itemprop", "itemid"}
        rdfa = {
            "typeof",
            "property",
            "resource",
            "about",
            "vocab",
            "datatype",
            "rel",
            "inlist",
            "prefix",
        }
        value_attributes = {"content", "href", "src", "datetime", "value"}
        rdfa_markers = rdfa - {"rel"}
        formats = (("microdata", microdata), ("rdfa", rdfa_markers))
        for format_name, markers in formats:
            if markers.intersection(attributes):
                selected = markers | value_attributes
                observed = {name: value for name, value in attributes.items() if name in selected}
                self._markup_stack.append(
                    _MarkupBuilder(format_name, tag, self._next_structured_order(), observed)
                )
        if tag in _VOID_ELEMENTS:
            self._finish_markup(tag)

    def _finish_markup(self, tag: str) -> None:
        for index in range(len(self._markup_stack) - 1, -1, -1):
            if self._markup_stack[index].tag == tag:
                closing = self._markup_stack[index:]
                del self._markup_stack[index:]
                for element in reversed(closing):
                    self._store_markup(element)
                if tag not in _VOID_ELEMENTS:
                    return

    def _store_markup(self, element: _MarkupBuilder) -> None:
        value = next(
            (
                element.attributes[name]
                for name in ("content", "href", "src", "datetime", "value")
                if element.attributes.get(name) is not None
            ),
            _normalize_text("".join(element.text)) or None,
        )
        self.structured_data.append(
            StructuredData(
                format=element.format,
                order=element.order,
                data=MappingProxyType(
                    {
                        "tag": element.tag,
                        "attributes": MappingProxyType(element.attributes),
                        "value": value,
                    }
                ),
            )
        )

    def _finish_jsonld(self) -> None:
        if self._active_jsonld is None:
            return
        try:
            data = _freeze_json(json.loads("".join(self._active_jsonld.text)))
        except (json.JSONDecodeError, RecursionError):
            self.extraction_errors.append("invalid_json_ld")
        else:
            self.structured_data.append(
                StructuredData("json-ld", self._active_jsonld.order, data)
            )
        self._active_jsonld = None

    def build_controls(self) -> tuple[Control, ...]:
        controls = []
        for index, control in enumerate(self.controls):
            attributes = tuple(
                (name, value)
                for name, value in control.attributes.items()
                if name in _CONTROL_ATTRIBUTES
            )
            labels = []
            aria_label = control.attributes.get("aria-label")
            if aria_label and (value := _normalize_text(aria_label)):
                labels.append(value)
            for element_id in (control.attributes.get("aria-labelledby") or "").split():
                if value := self._id_text.get(element_id):
                    labels.append(value)
            if element_id := control.attributes.get("id"):
                labels.extend(self._labels_by_id.get(element_id, ()))
            labels.extend(self._nested_labels.get(index, ()))
            if control.tag == "button" and (value := _normalize_text("".join(control.text))):
                labels.append(value)
            controls.append(
                Control(
                    tag=control.tag,
                    attributes=attributes,
                    labels=tuple(dict.fromkeys(labels)),
                )
            )
        return tuple(controls)


def extract_structure(page: IngestedPage) -> StructurePage:
    parser = _StructureParser()
    if page.fetch_status == "success" and page.html is not None:
        parser.feed(page.html)
        parser.close()
        parser.finish()

    return StructurePage(
        page_id=page.page_id,
        url=page.url,
        final_url=page.final_url,
        sources=page.sources,
        fetch_status=page.fetch_status,
        fetch_attempts=page.fetch_attempts,
        fetch_error=page.fetch_error,
        ingest_error=page.ingest_error,
        title=parser.title,
        declared_language=parser.declared_language,
        headings=tuple(_freeze_heading(heading) for heading in parser.headings),
        block_counts=_count_blocks(parser.blocks),
        blocks=tuple(parser.blocks),
        links=tuple(parser.links),
        structured_data=tuple(sorted(parser.structured_data, key=lambda item: item.order)),
        controls=parser.build_controls(),
        extraction_errors=tuple(parser.extraction_errors),
        meta_description=parser.meta_description,
    )


def _freeze_heading(heading: _HeadingBuilder) -> Heading:
    return Heading(
        level=heading.level,
        text=_normalize_text(heading.text),
        children=tuple(_freeze_heading(child) for child in heading.children),
    )


def _count_blocks(blocks: list[BlockObservation]) -> tuple[tuple[str, int], ...]:
    counts: dict[str, int] = {}
    for block in blocks:
        counts[block.kind] = counts.get(block.kind, 0) + 1
    return tuple(counts.items())


def _freeze_json(value: object) -> object:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_json(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json(item) for item in value)
    return value


def _normalize_text(value: str) -> str:
    return " ".join(value.split())
