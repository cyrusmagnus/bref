# Spec: Canonical Analyze document evidence

Status: implemented incrementally

## Purpose

Create one deterministic text extraction per local HTML page and reuse its text, section assignment, content-zone observations, and source offsets in page-level analyses. The model is evidence-oriented: it preserves text and structure without interpreting content or calling an AI service.

## Current model

`bref.analyze.document` provides immutable `CanonicalDocument`, `DocumentSection`, and `DocumentFragment` records. A successful page has full extracted visible text; heading sections and recognized text fragments receive stable page-scoped IDs of the form `<page_id>:section:<order>` and `<page_id>:fragment:<order>`. Character offsets refer to the extracted full-text string. Sections link to fragments; fragments link to their section when one exists. Section offsets point into `pages.jsonl` `full_text`, avoiding a duplicate copy of section text.

The shared standard-library HTML parser preserves inline text runs, inserts boundaries for block elements and independent links/buttons, and ignores script/style/title/template/noscript content. It extracts headings, paragraphs, list items, table cells/headers, quotes, definition entries, and captions. Zones use observable landmark tags, ARIA roles, and breadcrumb labels/classes; uncertain zones remain `unknown`.

Language and Facts consume the same `TextExtraction` object in the Analyze runner. Structure retains its specialized parser for links, controls, metadata, and markup, while using the shared boundary-tag vocabulary for captured text. This avoids forcing unrelated structural parsing through text-only logic.

## Export contract

Schema version 7 adds `full_text` to each `pages.jsonl` row and adds `sections.jsonl` and `fragments.jsonl`. The legacy module-oriented artifacts remain available. Full content is additive evidence; it is not truncated to build corpus statistics or a summary. `analysis.json` includes record counts for the new artifacts.

## Current limitations

This model is an initial canonical text/evidence layer, not a full DOM. It does not yet retain complete DOM paths, nested list/table objects with spans, media metadata, sentence records, or evidence-function tags such as CTA/commercial/author. Zones are conservative structural heuristics, not semantic classifications. `TextFragment` covers recognized block elements, while `full_text` remains the authoritative source for all extracted visible text.

No third-party parser was added; the existing offline Python `HTMLParser` approach is retained to avoid dependency/platform cost and preserve autonomous Analyze operation.
