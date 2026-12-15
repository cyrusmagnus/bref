"""Exact normalized fragment overlap, distinct from lexical vocabulary Jaccard."""

import hashlib
from collections import defaultdict
from dataclasses import dataclass

from rapidfuzz import fuzz

from bref.analyze.document import CanonicalDocument


@dataclass(frozen=True)
class ExactFragmentOverlap:
    content_hash: str
    normalization: str
    fragment_kind: str
    fragment_ids: tuple[str, ...]
    page_ids: tuple[str, ...]
    comparison_method: str = "sha256_exact_normalized_text"


@dataclass(frozen=True)
class FuzzyFragmentOverlap:
    fragment_kind: str
    fragment_ids: tuple[str, str]
    page_ids: tuple[str, str]
    similarity_value: float
    threshold: float
    comparison_method: str
    candidate_method: str
    normalization: str
    candidate_parameters: tuple[tuple[str, int | float], ...]


def exact_fragment_overlaps(
    documents: tuple[CanonicalDocument, ...],
) -> tuple[ExactFragmentOverlap, ...]:
    return tuple(iter_exact_fragment_overlaps(documents))


def iter_exact_fragment_overlaps(documents: tuple[CanonicalDocument, ...]):
    groups: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for document in documents:
        for fragment in document.fragments:
            if not fragment.is_atomic:
                continue
            normalized = " ".join(fragment.text.casefold().split())
            if normalized:
                digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                groups[(fragment.kind, digest)].append((document.page_id, fragment.fragment_id))

    yield from (
        ExactFragmentOverlap(
            content_hash=digest,
            normalization="whitespace_casefold",
            fragment_kind=kind,
            fragment_ids=tuple(fragment_id for _, fragment_id in occurrences),
            page_ids=tuple(dict.fromkeys(page_id for page_id, _ in occurrences)),
        )
        for (kind, digest), occurrences in sorted(groups.items())
        if len({page_id for page_id, _ in occurrences}) > 1
    )


def fuzzy_fragment_overlaps(
    documents: tuple[CanonicalDocument, ...],
    *,
    threshold: float = 85.0,
    min_length: int = 16,
    min_length_ratio: float = 0.8,
    max_posting: int = 500,
) -> tuple[FuzzyFragmentOverlap, ...]:
    return tuple(iter_fuzzy_fragment_overlaps(
        documents,
        threshold=threshold,
        min_length=min_length,
        min_length_ratio=min_length_ratio,
        max_posting=max_posting,
    ))


def iter_fuzzy_fragment_overlaps(
    documents: tuple[CanonicalDocument, ...],
    *,
    threshold: float = 85.0,
    min_length: int = 16,
    min_length_ratio: float = 0.8,
    max_posting: int = 500,
):
    if not 0 <= threshold <= 100:
        raise ValueError("threshold must be between 0 and 100.")
    if min_length < 1 or not 0 < min_length_ratio <= 1 or max_posting < 2:
        raise ValueError("Invalid fuzzy-overlap candidate parameters.")

    records = []
    for document in documents:
        for fragment in document.fragments:
            if not fragment.is_atomic:
                continue
            normalized = " ".join(fragment.text.casefold().split())
            if len(normalized) >= min_length:
                records.append((document.page_id, fragment, normalized))
    records.sort(key=lambda item: (item[0], item[1].char_start, item[1].fragment_id))

    postings: dict[tuple[str, str], list[int]] = {}
    for index, (page_id, fragment, text) in enumerate(records):
        shingles = {text[start:start + 3] for start in range(len(text) - 2)}
        for shingle in shingles:
            postings.setdefault((fragment.kind, shingle), []).append(index)

    candidate_pairs = set()
    for indexes in postings.values():
        if len(indexes) > max_posting:
            continue
        for offset, right in enumerate(indexes):
            for left in indexes[:offset]:
                if records[left][0] != records[right][0]:
                    candidate_pairs.add((left, right))

    parameters = (
        ("shingle_width", 3),
        ("min_length", min_length),
        ("min_length_ratio", min_length_ratio),
        ("max_posting", max_posting),
    )
    for left_index, right_index in sorted(candidate_pairs):
        left_page, left_fragment, left_text = records[left_index]
        right_page, right_fragment, right_text = records[right_index]
        if left_text == right_text:
            continue
        if min(len(left_text), len(right_text)) / max(len(left_text), len(right_text)) < min_length_ratio:
            continue
        score = float(fuzz.ratio(left_text, right_text))
        if score < threshold:
            continue
        yield FuzzyFragmentOverlap(
            fragment_kind=left_fragment.kind,
            fragment_ids=(left_fragment.fragment_id, right_fragment.fragment_id),
            page_ids=(left_page, right_page),
            similarity_value=score,
            threshold=threshold,
            comparison_method="rapidfuzz.fuzz.ratio",
            candidate_method="shared_character_3gram",
            normalization="whitespace_casefold",
            candidate_parameters=parameters,
        )
