# Analyze Iteration 2 Plan

Source: user-provided "bref — вторая итерация развития аналитического движка". Existing Analyze V1 plan/checklists are preserved.

## Overview

Improve evidence fidelity before expanding interpretation-oriented statistics. Preserve schema-v7 contracts where additive changes suffice; bump schema only for actual incompatible output changes. No AI APIs, embeddings, fresh network fetches, or destructive text filters.

## Decisions and constraints

- Reuse the existing `TextExtraction` and `CanonicalDocument`; make their text/coordinates the source of truth.
- Keep raw extracted page text and source offsets immutable. Normalized views carry an explicit basis and offset mapping; never recover offsets with `str.find`.
- Keep dependencies minimal. Verify native-platform fit before adopting PyICU; grapheme fallback must be labeled, not passed off as words.
- Make changes additive, test-first, and in thin vertical slices. Update schema/docs when public serialized records change.
- Do not claim completion for any benchmark or capability that was not actually run and verified.

## Ordered task list

### Phase A — evidence and coordinate integrity
- [ ] A1: Baseline is recorded (full pytest and Ruff); inspect current contracts and preserve legacy tests.
- [ ] A2: Ensure every extracted text code point belongs to an atomic fragment; cover generic containers, controls, anchors, preformatted text; report coverage and avoid nested-text double counting.
- [x] A3: Add stable document/fragment/section coordinate references to token/fact/query evidence; remove fragment-coordinate recovery by `str.find`. Non-text metadata uses stable page-scoped order/IDs, not invented text spans.
- [x] A4: Feed the canonical document into Structure; reuse canonical headings/text/IDs and keep parsing only for structure-specific attributes/metadata and accessibility relationships.
- [ ] A5: Preserve numeric and alphanumeric tokens; prevent query/n-gram adjacency across significant numbers and structural blocks.
- [ ] A6: Correct token-query matching to respect fragment/sentence/block boundaries, expose all occurrence records and retain bounded preview only.
- [ ] A7: Improve multilingual segmentation with a tested adapter or explicit, quality-labeled fallback; record method/version/unit and avoid character units mislabeled as words.
- [ ] A8: Propagate content zones and extraction methods to analysis/corpus outputs.

### Phase B — structured observations
- [ ] B1: Add explicit tables, rows/cells/header associations and spans.
- [ ] B2: Add nested lists with item/parent/order references.
- [ ] B3: Add media and source-separated metadata observations.
- [ ] B4: Regression-test structured data formats and error reporting.
- [x] B5: Expand fact candidates with IDs, source spans, typed/ambiguous normalized values; test false-positive bounds. Only strict ISO dates normalize; ambiguous locale numeric dates remain raw.
- [ ] B6: Expand link model with resolved/raw URLs, context, types, host/domain distinction; remain offline.

### Phase C — corpus and retrieval evidence
- [ ] C1: Define deterministic corpora by cluster, GEO, language, zone and token representation without duplicate-page membership.
- [ ] C2: Separate surface and lemma statistics; configurable n-grams; add section relevance and explicit score methodology.
- [ ] C3: Add occurrence index/KWIC and boundary-safe query matches.
- [ ] C4: Add bounded co-occurrence modes and complete collocation provenance.
- [ ] C5: Add optional, clearly labeled keyphrase candidates and fuzzy overlaps only if documented dependencies justify them.
- [ ] C6: Add descriptive structure/length/diversity metrics without unsupported universal readability scores.

### Phase D — research and access
- [ ] D1: Extend deterministic per-language/corpus/zone research summaries and configurable top-N metadata.
- [ ] D2: Generate lossless, deterministic per-page Markdown representations.
- [ ] D3: Add efficient selective local data access and split large artifacts only where measured size/use warrants it.
- [ ] D4: Provide evidence surfaces for commercial, authorship, and GEO/AEO observations without semantic scores.

### Phase E — performance and publication safety
- [ ] E1: Measure existing runtime/memory/output sizes on a fixed local corpus.
- [ ] E2: Add optional deterministic page concurrency only if measurements justify it.
- [ ] E3: Measure/optimize corpus memory without dropping rare observations.
- [ ] E4: Make publication generation-safe; extend manifest provenance/completeness and isolate page/module errors.
- [ ] E5: Add cache only if measured repeated work warrants it and keys include all method/schema inputs.

### Final checkpoint
- [ ] Full tests, Ruff, compile check and diff check pass.
- [ ] Offline integration test validates evidence references and manifest checksums.
- [ ] Performance comparison reports measured numbers or explicitly states why unavailable.
- [ ] Document completed, partial, deferred work, dependencies, limitations, and artifact contract.

## Risks

| Risk | Mitigation |
|---|---|
| New fragment coverage creates duplicate lexical counts | Separate atom spans from structural containers; corpus counts use non-overlapping atoms only. |
| Native tokenizer is hard to install across Windows/Linux | Test target environments before selecting PyICU; expose fallback quality/method. |
| Schema changes break existing consumers | Prefer additive records and explicit schema-version migration tests. |
| Scope exceeds one implementation pass | Preserve this ordered checklist and report partial work truthfully; do not claim unverified tasks. |
| Full-text offset mapping is corrupted by normalization | Carry source spans through extraction and transform operations; never search normalized text to reconstruct spans. |
