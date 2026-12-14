import json
from dataclasses import dataclass, field
from html.parser import HTMLParser
from types import MappingProxyType
from urllib.parse import urljoin, urlsplit

import tldextract

from bref.analyze.document import CanonicalDocument, DocumentSection, build_document
from bref.analyze.ingest import IngestedPage
from bref.analyze.structure_models import (
    BlockObservation,
    Control,
    Heading,
    Link,
    ListItemObservation,
    ListObservation,
    MediaObservation,
    PageMetadata,
    StructuredData,
    StructurePage,
    TableCell,
    TableObservation,
)
from bref.analyze.text import (
    TEXT_BOUNDARY_TAGS,
    TEXT_FRAGMENT_TAGS,
    classify_content_zone,
)


@dataclass
class _HeadingBuilder:
    level: int
    order: int
    text: str = ""
    children: list["_HeadingBuilder"] = field(default_factory=list)


@dataclass
class _LinkBuilder:
    href: str
    element_order: int | None
    rel: tuple[str, ...]
    section_order: int | None
    zone: str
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


@dataclass
class _MediaBuilder:
    order: int
    tag: str
    attributes: dict[str, str | None]
    section_order: int | None
    zone: str
    caption: list[str] = field(default_factory=list)
    caption_element_order: int | None = None


@dataclass
class _TableCellBuilder:
    source_order: int
    kind: str
    text: list[str]
    row_span: int
    column_span: int
    scope: str | None
    headers: tuple[str, ...]
    source_element_id: str | None


@dataclass
class _TableBuilder:
    order: int
    section_order: int | None
    role: str | None
    layout_hint: bool
    rows: list[list[_TableCellBuilder]] = field(default_factory=list)
    caption: list[str] = field(default_factory=list)
    caption_source_order: int | None = None


@dataclass
class _ListItemBuilder:
    item_id: str
    source_order: int
    parent_item_id: str | None
    text: list[str] = field(default_factory=list)
    child_ids: list[str] = field(default_factory=list)


@dataclass
class _ListBuilder:
    list_id: str
    order: int
    kind: str
    start: int | None
    parent_list_id: str | None
    parent_item_id: str | None
    section_order: int | None
    items: list[_ListItemBuilder] = field(default_factory=list)
    child_list_ids: list[str] = field(default_factory=list)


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
_TLD_EXTRACT = tldextract.TLDExtract(
    suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True
)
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
    def __init__(self, page_id: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_id = page_id
        self.title: str | None = None
        self.meta_description: str | None = None
        self._has_standard_description = False
        self.declared_language: str | None = None
        self.metadata: list[PageMetadata] = []
        self.media: list[_MediaBuilder] = []
        self._zone_stack: list[tuple[str, str]] = []
        self._active_figure: _MediaBuilder | None = None
        self._active_figure_caption: list[str] | None = None
        self._ignored_subtree_stack: list[str] = []
        self.base_href: str | None = None
        self.headings: list[_HeadingBuilder] = []
        self.links: list[_LinkBuilder] = []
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
        self._tag_fragment_orders: dict[str, int] = {}
        self._table_order = 0
        self._list_order = 0
        self._table_stack: list[_TableBuilder] = []
        self._table_cell_stack: list[_TableCellBuilder] = []
        self._tables: list[_TableBuilder] = []
        self._list_stack: list[_ListBuilder] = []
        self._list_item_stack: list[_ListItemBuilder] = []
        self._lists: list[_ListBuilder] = []
        self._list_item_order = 0
        self._active_table_caption: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored_subtree_stack:
            if tag not in _VOID_ELEMENTS:
                self._ignored_subtree_stack.append(tag)
            return
        if tag in {"noscript", "template"}:
            self._ignored_subtree_stack.append(tag)
            return
        source_order = None
        if self._raw_text_tag is None and self._title_chunks is None and tag in TEXT_FRAGMENT_TAGS:
            source_order = self._tag_fragment_orders.get(tag, 0)
            self._tag_fragment_orders[tag] = source_order + 1
        if tag in TEXT_BOUNDARY_TAGS:
            self._append_text_boundary()
        attributes = dict(attrs)
        zone = classify_content_zone(tag, attributes)
        if zone is not None:
            self._zone_stack.append((tag, zone))
        if tag in {"script", "style"}:
            self._raw_text_tag = tag
        if tag == "html" and attributes.get("lang"):
            self.declared_language = attributes["lang"]
            self._add_metadata("language", attributes["lang"], "html[lang]")
        elif tag == "title":
            self._title_chunks = []
        elif tag == "caption" and self._table_stack:
            self._active_table_caption = self._table_stack[-1].caption
            self._table_stack[-1].caption_source_order = source_order
        elif tag == "meta":
            self._observe_meta(attributes)
        elif tag == "base" and attributes.get("href") and self.base_href is None:
            self.base_href = attributes["href"]
            self._add_metadata("base", attributes["href"], "base[href]")
        elif tag == "link":
            self._observe_link_metadata(attributes)
        elif tag == "a" and attributes.get("href") is not None:
            self._finish_link()
            self._active_link = _LinkBuilder(
                attributes["href"],
                source_order,
                tuple((attributes.get("rel") or "").casefold().split()),
                self._heading_count - 1 if self._heading_count else None,
                self._zone_stack[-1][1] if self._zone_stack else "unknown",
            )
        if tag in {"img", "video", "audio", "iframe", "source", "track", "figure", "object", "embed"}:
            media = _MediaBuilder(
                len(self.media),
                tag,
                attributes,
                self._heading_count - 1 if self._heading_count else None,
                self._zone_stack[-1][1] if self._zone_stack else "unknown",
            )
            self.media.append(media)
            if tag == "figure":
                self._active_figure = media
        elif tag == "figcaption" and self._active_figure is not None:
            self._active_figure_caption = self._active_figure.caption
            self._active_figure.caption_element_order = source_order
        elif len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self._finish_heading()
            self._active_heading = self._add_heading(int(tag[1]))

        if self._raw_text_tag is None:
            self._start_table_or_cell(tag, attributes, source_order)
            self._start_list_or_item(tag, attributes, source_order)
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
        if self._ignored_subtree_stack:
            for index in range(len(self._ignored_subtree_stack) - 1, -1, -1):
                if self._ignored_subtree_stack[index] == tag:
                    del self._ignored_subtree_stack[index:]
                    break
            return
        if tag in {"td", "th"}:
            self._finish_table_cell(tag)
        if tag == "caption" and self._table_stack:
            self._active_table_caption = None
        if tag == "figcaption":
            self._active_figure_caption = None
        if tag == "figure":
            self._active_figure = None
        if tag in {"ul", "ol"}:
            self._finish_list(tag)
        if tag == "li":
            self._finish_list_item()
        if tag == "table":
            self._finish_table()
        if tag == "title" and self._title_chunks is not None:
            title = _normalize_text("".join(self._title_chunks))
            if title:
                self._add_metadata("title", title, "title")
                if self.title is None:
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
        for index in range(len(self._zone_stack) - 1, -1, -1):
            if self._zone_stack[index][0] == tag:
                del self._zone_stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._ignored_subtree_stack:
            return
        if self._active_figure_caption is not None:
            self._active_figure_caption.append(data)
        if self._active_table_caption is not None:
            self._active_table_caption.append(data)
        if self._table_cell_stack:
            self._table_cell_stack[-1].text.append(data)
        if self._list_item_stack:
            self._list_item_stack[-1].text.append(data)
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
        while self._table_stack:
            self._finish_table()
        while self._list_item_stack:
            self._finish_list_item()
        while self._list_stack:
            self._finish_list(self._list_stack[-1].kind)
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
            if title:
                self._add_metadata("title", title, "title")
                if self.title is None:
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
        node = _HeadingBuilder(level, self._heading_count)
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
            self._active_link.text = [_normalize_text("".join(self._active_link.text))]
            self.links.append(self._active_link)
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

    def _start_table_or_cell(
        self, tag: str, attributes: dict[str, str | None], source_order: int | None
    ) -> None:
        if tag == "table":
            role = attributes.get("role")
            classes = (attributes.get("class") or "").casefold().split()
            table = _TableBuilder(
                self._table_order,
                self._heading_count - 1 if self._heading_count else None,
                role,
                role in {"presentation", "none"} or "layout" in classes,
            )
            self._table_order += 1
            self._tables.append(table)
            self._table_stack.append(table)
        elif tag == "tr" and self._table_stack:
            self._table_stack[-1].rows.append([])
        elif tag in {"td", "th"} and self._table_stack:
            table = self._table_stack[-1]
            if not table.rows:
                table.rows.append([])
            cell = _TableCellBuilder(
                source_order if source_order is not None else -1,
                "header" if tag == "th" else "data",
                [],
                _html_span(attributes.get("rowspan"), 65534),
                _html_span(attributes.get("colspan"), 1000),
                attributes.get("scope"),
                tuple((attributes.get("headers") or "").split()),
                attributes.get("id"),
            )
            table.rows[-1].append(cell)
            self._table_cell_stack.append(cell)

    def _start_list_or_item(
        self, tag: str, attributes: dict[str, str | None], source_order: int | None
    ) -> None:
        if tag in {"ul", "ol"}:
            parent_list = self._list_stack[-1] if self._list_stack else None
            parent_item = self._list_item_stack[-1] if self._list_item_stack else None
            list_id = f"{self.page_id}:list:{self._list_order}"
            listing = _ListBuilder(
                list_id,
                self._list_order,
                "ordered" if tag == "ol" else "unordered",
                _optional_html_int(attributes.get("start")) if tag == "ol" else None,
                parent_list.list_id if parent_list else None,
                parent_item.item_id if parent_item else None,
                self._heading_count - 1 if self._heading_count else None,
            )
            self._list_order += 1
            if parent_list:
                parent_list.child_list_ids.append(list_id)
            self._lists.append(listing)
            self._list_stack.append(listing)
        elif tag == "li" and self._list_stack:
            listing = self._list_stack[-1]
            parent_item = listing.items[-1] if listing.items and listing.parent_item_id is None else None
            item_id = f"{listing.list_id}:item:{len(listing.items)}"
            item = _ListItemBuilder(
                item_id,
                source_order if source_order is not None else -1,
                parent_item.item_id if parent_item else listing.parent_item_id,
            )
            if parent_item:
                parent_item.child_ids.append(item_id)
            listing.items.append(item)
            self._list_item_stack.append(item)

    def _finish_table_cell(self, tag: str) -> None:
        expected = "header" if tag == "th" else "data"
        for index in range(len(self._table_cell_stack) - 1, -1, -1):
            if self._table_cell_stack[index].kind == expected:
                del self._table_cell_stack[index:]
                return

    def _finish_table(self) -> None:
        if self._table_stack:
            self._table_stack.pop()
        self._active_table_caption = None

    def _finish_list_item(self) -> None:
        if self._list_item_stack:
            self._list_item_stack.pop()

    def _finish_list(self, kind: str) -> None:
        expected = "ordered" if kind in {"ol", "ordered"} else "unordered"
        for index in range(len(self._list_stack) - 1, -1, -1):
            if self._list_stack[index].kind == expected:
                del self._list_stack[index:]
                return

    def _add_metadata(self, name: str, value: str, source: str) -> None:
        self.metadata.append(PageMetadata(name, value, source, len(self.metadata)))

    def _observe_meta(self, attributes: dict[str, str | None]) -> None:
        content = attributes.get("content")
        if content is None:
            return
        if attributes.get("name"):
            source_attribute = "name"
            name = attributes["name"].casefold()
        elif attributes.get("property"):
            source_attribute = "property"
            name = attributes["property"].casefold()
        elif attributes.get("http-equiv"):
            source_attribute = "http-equiv"
            name = attributes["http-equiv"].casefold()
        else:
            return
        self._add_metadata(name, content, f"meta[{source_attribute}={name}]")
        if name == "description" and not self._has_standard_description:
            self.meta_description = _normalize_text(content)
            self._has_standard_description = True
        elif name == "og:description" and self.meta_description is None:
            self.meta_description = _normalize_text(content)

    def _observe_link_metadata(self, attributes: dict[str, str | None]) -> None:
        href = attributes.get("href")
        if not href:
            return
        relations = set((attributes.get("rel") or "").casefold().split())
        if "canonical" in relations:
            self._add_metadata("canonical", href, "link[rel=canonical]")
        if attributes.get("hreflang"):
            self._add_metadata(
                "hreflang", f"{attributes['hreflang']}={href}", "link[rel=alternate][hreflang]"
            )
        if "preload" in relations:
            self._add_metadata("preload", href, "link[rel=preload]")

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
                    control_id=f"{self.page_id}:control:{index}",
                )
            )
        return tuple(controls)


def extract_structure(
    page: IngestedPage, document: CanonicalDocument | None = None
) -> StructurePage:
    document = document or build_document(page)
    if document.page_id != page.page_id:
        raise ValueError("Canonical document page ID must match the structure input.")
    parser = _StructureParser(page.page_id)
    if page.fetch_status == "success" and page.html is not None:
        parser.feed(page.html)
        parser.close()
        parser.finish()

    canonical_sections = {
        section.order: section
        for section in document.sections
        if section.order is not None
    } if document is not None else {}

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
        headings=tuple(_freeze_heading(heading, canonical_sections) for heading in parser.headings),
        block_counts=_count_blocks(parser.blocks),
        blocks=tuple(parser.blocks),
        links=_build_links(page, parser.links, document, parser.base_href),
        structured_data=tuple(sorted(parser.structured_data, key=lambda item: item.order)),
        controls=parser.build_controls(),
        extraction_errors=tuple(parser.extraction_errors),
        meta_description=parser.meta_description,
        tables=_build_tables(page.page_id, parser._tables, document),
        lists=_build_lists(page.page_id, parser._lists, document),
        metadata=_build_metadata(page, parser.metadata, parser.base_href),
        media=_build_media(page, parser.media, document, parser.base_href),
    )


def _build_tables(page_id, builders, document):
    fragments = _fragments_by_tag(document)
    sections = {section.order: section.section_id for section in document.sections if section.order is not None} if document else {}
    result = []
    for table in builders:
        occupied: dict[int, list[tuple[int, int]]] = {}
        positions = []
        column_count = 0
        for row_index, cells in enumerate(table.rows):
            column = 0
            row_positions = []
            for cell in cells:
                intervals = occupied.get(row_index, ())
                while True:
                    collision = next((end for start, end in intervals if start <= column < end), None)
                    if collision is None:
                        break
                    column = collision
                row_span = min(cell.row_span, max(1, len(table.rows) - row_index))
                column_span = cell.column_span
                for covered_row in range(row_index, min(len(table.rows), row_index + row_span)):
                    occupied.setdefault(covered_row, []).append((column, column + column_span))
                row_positions.append((cell, column, row_span, column_span, row_index))
                column += column_span
                column_count = max(column_count, column)
            positions.append(row_positions)

        cell_ids = {
            id(cell): f"{page_id}:table:{table.order}:cell:{row_index}:{column}"
            for row in positions
            for cell, column, _, _, row_index in row
        }
        html_ids = {
            cell.source_element_id: cell_ids[id(cell)]
            for row in positions
            for cell, _, _, _, _ in row
            if cell.source_element_id
        }
        row_models = []
        for row in positions:
            row_models.append(tuple(
                TableCell(
                    cell_id=cell_ids[id(cell)],
                    page_id=page_id,
                    row_index=row_index,
                    column_index=column,
                    row_span=row_span,
                    column_span=column_span,
                    kind=cell.kind,
                    text=_fragment_text(
                        fragments,
                        "th" if cell.kind == "header" else "td",
                        cell.source_order,
                        "".join(cell.text),
                    ),
                    fragment_id=(
                        _fragment_for_tag(fragments, "th" if cell.kind == "header" else "td", cell.source_order).fragment_id
                        if _fragment_for_tag(fragments, "th" if cell.kind == "header" else "td", cell.source_order)
                        else None
                    ),
                    section_id=(
                        _fragment_for_tag(fragments, "th" if cell.kind == "header" else "td", cell.source_order).section_id
                        if _fragment_for_tag(fragments, "th" if cell.kind == "header" else "td", cell.source_order)
                        else sections.get(table.section_order)
                    ),
                    header_ids=_table_header_ids(cell, column, row_index, positions, cell_ids, html_ids),
                    source_element_id=cell.source_element_id,
                )
                for cell, column, row_span, column_span, row_index in row
            ))
        fragment_ids = []
        caption_fragment = _fragment_for_tag(fragments, "caption", table.caption_source_order)
        if caption_fragment:
            fragment_ids.append(caption_fragment.fragment_id)
        fragment_ids.extend(
            _fragment_for_tag(fragments, "th" if cell.kind == "header" else "td", cell.source_order).fragment_id
            for row in table.rows for cell in row
            if _fragment_for_tag(fragments, "th" if cell.kind == "header" else "td", cell.source_order)
        )
        section_id = next(
            (cell.section_id for row in row_models for cell in row if cell.section_id),
            sections.get(table.section_order),
        )
        result.append(TableObservation(
            table_id=f"{page_id}:table:{table.order}",
            page_id=page_id,
            order=table.order,
            section_id=section_id,
            caption=_fragment_text(
                fragments, "caption", table.caption_source_order, "".join(table.caption)
            ) or None,
            rows=tuple(row_models),
            row_count=len(table.rows),
            column_count=column_count,
            fragment_ids=tuple(dict.fromkeys(fragment_ids)),
            role=table.role,
            layout_hint=table.layout_hint,
        ))
    return tuple(result)


def _table_header_ids(cell, column, row_index, rows, cell_ids, html_ids):
    if cell.headers:
        return tuple(dict.fromkeys(html_ids[item] for item in cell.headers if item in html_ids))
    header_ids = []
    for row in rows:
        for header, header_column, _, header_span, header_row in row:
            if header.kind != "header" or header is cell:
                continue
            overlaps_column = header_column < column + cell.column_span and column < header_column + header_span
            if (
                header_row == row_index and header_column < column and header.scope != "col"
                or header_row < row_index and overlaps_column and header.scope in {None, "col", "colgroup"}
            ):
                header_ids.append(cell_ids[id(header)])
    return tuple(dict.fromkeys(header_ids))


def _build_lists(page_id, builders, document):
    fragments = _fragments_by_tag(document)
    result = []
    for listing in builders:
        items = tuple(
            ListItemObservation(
                item_id=item.item_id,
                page_id=page_id,
                parent_item_id=item.parent_item_id,
                order=index,
                text=_fragment_text(fragments, "li", item.source_order, "".join(item.text)),
                fragment_id=_fragment_for_tag(fragments, "li", item.source_order).fragment_id
                if _fragment_for_tag(fragments, "li", item.source_order) else None,
                section_id=_fragment_for_tag(fragments, "li", item.source_order).section_id
                if _fragment_for_tag(fragments, "li", item.source_order) else None,
                child_item_ids=tuple(item.child_ids),
            )
            for index, item in enumerate(listing.items)
        )
        result.append(ListObservation(
            list_id=listing.list_id,
            page_id=page_id,
            order=listing.order,
            kind=listing.kind,
            start=listing.start,
            parent_list_id=listing.parent_list_id,
            parent_item_id=listing.parent_item_id,
            section_id=next((item.section_id for item in items if item.section_id), None),
            items=items,
            child_list_ids=tuple(listing.child_list_ids),
            fragment_ids=tuple(item.fragment_id for item in items if item.fragment_id),
        ))
    return tuple(result)


def _build_metadata(page, metadata, base_href):
    base = _resolve_url(page.final_url or page.url, base_href) if base_href else (page.final_url or page.url)
    rows = []
    for item in metadata:
        raw_url = item.value
        if item.name == "hreflang" and "=" in raw_url:
            raw_url = raw_url.split("=", 1)[1]
        if item.name in {"canonical", "base", "preload", "hreflang"}:
            resolved = _resolve_url(base, raw_url)
            if item.name == "hreflang":
                resolved = f"{item.value.split('=', 1)[0]}={resolved}"
            rows.append(PageMetadata(item.name, item.value, item.source, item.order, resolved))
        else:
            rows.append(item)
    return tuple(rows)


def _build_links(page, builders, document, base_href):
    base = _resolve_url(page.final_url or page.url, base_href) if base_href else (page.final_url or page.url)
    base_host, base_domain = _host_and_domain(base)
    fragments = _fragments_by_tag(document)
    links = []
    for order, builder in enumerate(builders):
        resolved = _resolve_url(base, builder.href)
        host, registered_domain = _host_and_domain(resolved)
        scheme = urlsplit(resolved).scheme.casefold()
        if scheme == "mailto":
            link_type = "mailto"
        elif scheme == "tel":
            link_type = "tel"
        elif builder.href.startswith("#"):
            link_type = "fragment"
        elif scheme in {"http", "https"} and host:
            link_type = "internal" if host == base_host or registered_domain == base_domain else "external"
        else:
            link_type = "other"
        fragment = _fragment_for_tag(fragments, "a", builder.element_order)
        links.append(Link(
            href=builder.href,
            text=_fragment_text(fragments, "a", builder.element_order, "".join(builder.text)),
            link_id=f"{page.page_id}:link:{order}",
            page_id=page.page_id,
            resolved_url=resolved,
            host=host,
            registered_domain=registered_domain,
            rel=builder.rel,
            link_type=link_type,
            section_id=fragment.section_id if fragment else None,
            fragment_id=fragment.fragment_id if fragment else None,
            zone=fragment.zone if fragment else builder.zone,
        ))
    return tuple(links)


def _build_media(page, builders, document, base_href):
    fragments = _fragments_by_tag(document)
    sections = {section.order: section.section_id for section in document.sections if section.order is not None} if document else {}
    base = _resolve_url(page.final_url or page.url, base_href) if base_href else (page.final_url or page.url)
    result = []
    for builder in builders:
        source = builder.attributes.get("src")
        resolved_source = _resolve_url(base, source) if source else None
        caption_fragment = _fragment_for_tag(fragments, "figcaption", builder.caption_element_order)
        result.append(MediaObservation(
            media_id=f"{page.page_id}:media:{builder.order}",
            page_id=page.page_id,
            order=builder.order,
            tag=builder.tag,
            attributes=tuple(sorted(builder.attributes.items())),
            resolved_source=resolved_source,
            section_id=sections.get(builder.section_order),
            zone=builder.zone,
            caption=_fragment_text(
                fragments, "figcaption", builder.caption_element_order, "".join(builder.caption)
            ) or None,
            caption_fragment_id=caption_fragment.fragment_id if caption_fragment else None,
        ))
    return tuple(result)


def _host_and_domain(value):
    try:
        host = urlsplit(value).hostname
        if not host:
            return None, None
        host = host.casefold()
        extracted = _TLD_EXTRACT(host)
        domain = f"{extracted.domain}.{extracted.suffix}" if extracted.domain and extracted.suffix else None
        return host, domain
    except (ValueError, UnicodeError):
        return None, None


def _resolve_url(base, value):
    try:
        return urljoin(base, value)
    except (ValueError, UnicodeError):
        return value


def _fragments_by_tag(document):
    if document is None:
        return {}
    return {
        (fragment.dom_tag, fragment.element_order): fragment
        for fragment in document.fragments
        if fragment.element_order is not None
    }


def _fragment_for_tag(fragments, tag, order):
    return fragments.get((tag, order))


def _fragment_text(fragments, tag, order, fallback):
    fragment = _fragment_for_tag(fragments, tag, order)
    if fragment is not None and fragment.is_atomic:
        return fragment.text
    return _normalize_text(fallback)


def _optional_html_int(value):
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def _html_span(value, maximum):
    parsed = _optional_html_int(value)
    return parsed if parsed is not None and 1 <= parsed <= maximum else 1


def _freeze_heading(
    heading: _HeadingBuilder, sections: dict[int, DocumentSection] | None = None
) -> Heading:
    section = (sections or {}).get(heading.order)
    return Heading(
        level=heading.level,
        text=section.heading if section is not None else _normalize_text(heading.text),
        children=tuple(_freeze_heading(child, sections) for child in heading.children),
        section_id=section.section_id if section is not None else None,
        char_start=section.char_start if section is not None else None,
        char_end=section.char_end if section is not None else None,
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
