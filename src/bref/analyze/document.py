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
class FragmentCoverage:
    canonical_character_count: int
    content_character_count: int
    fragment_covered_character_count: int
    uncovered_character_count: int
    coverage_ratio: float
    uncovered_reasons: tuple[str, ...]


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
    is_atomic: bool = True
    child_fragment_ids: tuple[str, ...] = ()
    source_order: int | None = None
    element_order: int | None = None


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
    coverage: FragmentCoverage


def build_document(page: IngestedPage, extraction: TextExtraction | None = None) -> CanonicalDocument:
    """Build stable page-local section and fragment IDs from one text extraction."""
    extracted = extraction or (extract_text(page.html) if page.html is not None else extract_text(""))
    page_id = page.page_id
    section_ids = {section.order: f"{page_id}:section:{section.order}" for section in extracted.sections}
    if any(section_order is None for _, _, section_order in extracted.ranges):
        section_ids[None] = f"{page_id}:section:unheaded"
    fragments = _canonical_fragments(extracted, page_id, section_ids)
    coverage = _fragment_coverage(extracted.text, fragments)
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
        coverage=coverage,
    )


def _canonical_fragments(
    extracted: TextExtraction,
    page_id: str,
    section_ids: dict[int | None, str],
) -> tuple[DocumentFragment, ...]:
    records = [
        {
            "source_order": fragment.order,
            "element_order": fragment.element_order,
            "section_order": fragment.section_order,
            "kind": fragment.kind,
            "zone": fragment.zone,
            "text": fragment.text,
            "start": fragment.char_start,
            "end": fragment.char_end,
            "tag": fragment.tag,
            "record_id": index,
            "children": set(),
        }
        for index, fragment in enumerate(extracted.fragments)
    ]
    for parent_index, parent in enumerate(records):
        for child_index, child in enumerate(records):
            same_span = parent["start"] == child["start"] and parent["end"] == child["end"]
            contains = parent["start"] <= child["start"] and child["end"] <= parent["end"]
            if parent_index != child_index and contains and (
                not same_span or parent["source_order"] < child["source_order"]
            ):
                parent["children"].add(child["record_id"])

    atomic_intervals = _merge_intervals(
        (record["start"], record["end"])
        for record in records if not record["children"]
    )
    gaps = []
    cursor = 0
    for start, end in (*atomic_intervals, (len(extracted.text), len(extracted.text))):
        if cursor < start:
            raw = extracted.text[cursor:start]
            leading = len(raw) - len(raw.lstrip())
            text = raw.strip()
            if text:
                gap_start = cursor + leading
                parent = min(
                    (
                        record for record in records
                        if record["start"] <= gap_start < record["end"]
                    ),
                    key=lambda record: record["end"] - record["start"],
                    default=None,
                )
                section_order = parent["section_order"] if parent else _section_at(extracted, gap_start)
                gaps.append({
                    "source_order": len(records) + len(gaps),
                    "element_order": None,
                    "section_order": section_order,
                    "kind": "generic_text",
                    "zone": parent["zone"] if parent else "unknown",
                    "text": text,
                    "start": gap_start,
                    "end": gap_start + len(text),
                    "tag": "#text",
                    "record_id": len(records) + len(gaps),
                    "children": set(),
                })
        cursor = max(cursor, end)
    records.extend(gaps)
    records.sort(key=lambda record: (record["start"], -record["end"], record["source_order"]))
    order_by_record_id = {record["record_id"]: order for order, record in enumerate(records)}
    fragment_ids = [f"{page_id}:fragment:{order}" for order in range(len(records))]
    return tuple(
        DocumentFragment(
            fragment_id=fragment_ids[order],
            page_id=page_id,
            section_id=section_ids.get(record["section_order"]),
            kind=record["kind"],
            order=order,
            zone=record["zone"],
            text=record["text"],
            normalized_text=" ".join(record["text"].split()),
            char_start=record["start"],
            char_end=record["end"],
            dom_tag=record["tag"],
            is_atomic=not record["children"],
            child_fragment_ids=tuple(
                fragment_ids[order_by_record_id[index]] for index in sorted(record["children"])
            ),
            source_order=record["source_order"],
            element_order=record["element_order"],
        )
        for order, record in enumerate(records)
    )


def _section_at(extracted: TextExtraction, position: int) -> int | None:
    for start, end, section_order in extracted.ranges:
        if start <= position < end:
            return section_order
    return None


def _merge_intervals(intervals) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _fragment_coverage(
    text: str, fragments: tuple[DocumentFragment, ...]
) -> FragmentCoverage:
    intervals = _merge_intervals(
        (fragment.char_start, fragment.char_end)
        for fragment in fragments if fragment.is_atomic
    )
    merged: list[tuple[int, int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    content_count = sum(not character.isspace() for character in text)
    covered_count = sum(
        not character.isspace()
        for start, end in merged
        for character in text[start:end]
    )
    uncovered_count = content_count - covered_count
    return FragmentCoverage(
        canonical_character_count=len(text),
        content_character_count=content_count,
        fragment_covered_character_count=covered_count,
        uncovered_character_count=uncovered_count,
        coverage_ratio=covered_count / content_count if content_count else 1.0,
        uncovered_reasons=("uncovered_text",) if uncovered_count else (),
    )
