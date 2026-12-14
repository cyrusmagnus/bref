"""Immutable public observations produced by Analyze structure extraction."""

from dataclasses import dataclass

from bref.fetch.input import SerpSource


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    children: tuple["Heading", ...]
    section_id: str | None = None
    char_start: int | None = None
    char_end: int | None = None


@dataclass(frozen=True)
class Link:
    href: str
    text: str
    link_id: str | None = None
    page_id: str | None = None
    resolved_url: str | None = None
    host: str | None = None
    registered_domain: str | None = None
    rel: tuple[str, ...] = ()
    link_type: str = "other"
    section_id: str | None = None
    fragment_id: str | None = None
    zone: str = "unknown"
    domain_method: str = "tldextract_bundled_psl_offline"


@dataclass(frozen=True)
class PageMetadata:
    name: str
    value: str
    source: str
    order: int
    resolved_value: str | None = None


@dataclass(frozen=True)
class MediaObservation:
    media_id: str
    page_id: str
    order: int
    tag: str
    attributes: tuple[tuple[str, str | None], ...]
    resolved_source: str | None
    section_id: str | None
    zone: str
    caption: str | None = None
    caption_fragment_id: str | None = None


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
    control_id: str | None = None


@dataclass(frozen=True)
class TableCell:
    cell_id: str
    page_id: str
    row_index: int
    column_index: int
    row_span: int
    column_span: int
    kind: str
    text: str
    fragment_id: str | None
    section_id: str | None
    header_ids: tuple[str, ...]
    source_element_id: str | None


@dataclass(frozen=True)
class TableObservation:
    table_id: str
    page_id: str
    order: int
    section_id: str | None
    caption: str | None
    rows: tuple[tuple[TableCell, ...], ...]
    row_count: int
    column_count: int
    fragment_ids: tuple[str, ...]
    role: str | None
    layout_hint: bool


@dataclass(frozen=True)
class ListItemObservation:
    item_id: str
    page_id: str
    parent_item_id: str | None
    order: int
    text: str
    fragment_id: str | None
    section_id: str | None
    child_item_ids: tuple[str, ...]


@dataclass(frozen=True)
class ListObservation:
    list_id: str
    page_id: str
    order: int
    kind: str
    start: int | None
    parent_list_id: str | None
    parent_item_id: str | None
    section_id: str | None
    items: tuple[ListItemObservation, ...]
    child_list_ids: tuple[str, ...]
    fragment_ids: tuple[str, ...]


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
    tables: tuple[TableObservation, ...] = ()
    lists: tuple[ListObservation, ...] = ()
    metadata: tuple[PageMetadata, ...] = ()
    media: tuple[MediaObservation, ...] = ()
