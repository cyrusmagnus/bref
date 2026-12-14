"""Canonical, page-scoped text evidence assembled from local HTML."""

from dataclasses import dataclass
from typing import Literal

from bref.analyze.ingest import IngestedPage
from bref.analyze.text import TextExtraction, extract_text
from bref.fetch.input import SerpSource

ContentZone = Literal[
    "main", "header", "navigation", "footer", "sidebar", "breadcrumb", "modal", "unknown"
]


@dataclass(frozen=True)
class DocumentSection:
    section_id: str
    page_id: str
    parent_section_id: str | None
    heading: str
    heading_level: int
    order: int | None
    zone: ContentZone
    char_start: int
    char_end: int
    fragment_ids: tuple[str, ...]


@dataclass(frozen=True)
class DocumentFragment:
    fragment_id: str
    page_id: str
    section_id: str | None
    kind: str
    order: int
    zone: ContentZone
    text: str
    normalized_text: str
    char_start: int
    char_end: int
    dom_tag: str


@dataclass(frozen=True)
class CanonicalDocument:
    page_id: str
    url: str
    final_url: str | None
    sources: tuple[SerpSource, ...]
    text: str
    sections: tuple[DocumentSection, ...]
    fragments: tuple[DocumentFragment, ...]
    extraction: TextExtraction


def build_document(page: IngestedPage, extraction: TextExtraction | None = None) -> CanonicalDocument:
    """Build stable page-local section and fragment IDs from one text extraction."""
    extracted = extraction or (extract_text(page.html) if page.html is not None else extract_text(""))
    page_id = page.page_id
    section_ids = {section.order: f"{page_id}:section:{section.order}" for section in extracted.sections}
    if any(section_order is None for _, _, section_order in extracted.ranges):
        section_ids[None] = f"{page_id}:section:unheaded"
    fragments = tuple(
        DocumentFragment(
            fragment_id=f"{page_id}:fragment:{fragment.order}",
            page_id=page_id,
            section_id=section_ids.get(fragment.section_order),
            kind=fragment.kind,
            order=fragment.order,
            zone=fragment.zone,
            text=fragment.text,
            normalized_text=" ".join(fragment.text.split()),
            char_start=fragment.char_start,
            char_end=fragment.char_end,
            dom_tag=fragment.tag,
        )
        for fragment in sorted(extracted.fragments, key=lambda item: item.order)
    )
    fragments_by_section: dict[str, list[str]] = {}
    for fragment in fragments:
        if fragment.section_id is not None:
            fragments_by_section.setdefault(fragment.section_id, []).append(fragment.fragment_id)

    parent_stack: list[tuple[int, str]] = []
    sections = []
    section_spans: dict[int | None, tuple[int, int]] = {}
    for start, end, section_order in extracted.ranges:
        previous = section_spans.get(section_order)
        section_spans[section_order] = (
            min(start, previous[0]) if previous else start,
            max(end, previous[1]) if previous else end,
        )
    prelude_span = section_spans.get(None)
    if prelude_span is not None:
        char_start, char_end = prelude_span
        while char_start < char_end and extracted.text[char_start].isspace():
            char_start += 1
        while char_end > char_start and extracted.text[char_end - 1].isspace():
            char_end -= 1
        if char_start < char_end:
            prelude_id = section_ids[None]
            prelude_fragments = tuple(fragments_by_section.get(prelude_id, ()))
            prelude_zone = next(
                (fragment.zone for fragment in fragments if fragment.section_id == prelude_id),
                "unknown",
            )
            sections.append(
                DocumentSection(
                    section_id=prelude_id,
                    page_id=page_id,
                    parent_section_id=None,
                    heading="",
                    heading_level=0,
                    order=None,
                    zone=prelude_zone,
                    char_start=char_start,
                    char_end=char_end,
                    fragment_ids=prelude_fragments,
                )
            )
    for section in extracted.sections:
        while parent_stack and parent_stack[-1][0] >= section.level:
            parent_stack.pop()
        section_id = section_ids[section.order]
        char_start, char_end = section_spans.get(section.order, (0, 0))
        while char_start < char_end and extracted.text[char_start].isspace():
            char_start += 1
        while char_end > char_start and extracted.text[char_end - 1].isspace():
            char_end -= 1
        sections.append(
            DocumentSection(
                section_id=section_id,
                page_id=page_id,
                parent_section_id=parent_stack[-1][1] if parent_stack else None,
                heading=section.heading,
                heading_level=section.level,
                order=section.order,
                zone=section.zone,
                char_start=char_start,
                char_end=char_end,
                fragment_ids=tuple(fragments_by_section.get(section_id, ())),
            )
        )
        parent_stack.append((section.level, section_id))

    return CanonicalDocument(
        page_id=page_id,
        url=page.url,
        final_url=page.final_url,
        sources=page.sources,
        text=extracted.text,
        sections=tuple(sections),
        fragments=fragments,
        extraction=extracted,
    )
