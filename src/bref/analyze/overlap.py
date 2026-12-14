"""Exact normalized fragment overlap, distinct from lexical vocabulary Jaccard."""

import hashlib
from collections import defaultdict
from dataclasses import dataclass

from bref.analyze.document import CanonicalDocument


@dataclass(frozen=True)
class ExactFragmentOverlap:
    content_hash: str
    normalization: str
    fragment_kind: str
    fragment_ids: tuple[str, ...]
    page_ids: tuple[str, ...]


def exact_fragment_overlaps(
    documents: tuple[CanonicalDocument, ...],
) -> tuple[ExactFragmentOverlap, ...]:
    groups: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for document in documents:
        for fragment in document.fragments:
            normalized = " ".join(fragment.text.casefold().split())
            if normalized:
                digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                groups[(fragment.kind, digest)].append((document.page_id, fragment.fragment_id))

    return tuple(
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
