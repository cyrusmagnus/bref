# Spec: Canonical Analyze document evidence

Status: implemented incrementally

## Purpose

Create one deterministic text extraction per local HTML page and reuse its text, section assignment, content-zone observations, and source offsets in page-level analyses. The model is evidence-oriented: it preserves text and structure without interpreting content or calling an AI service.

## Current model

`bref.analyze.document` provides immutable `CanonicalDocument`, `DocumentSection`, and `DocumentFragment` records. A successful page has full extracted visible text; heading sections and recognized text fragments receive stable page-scoped IDs of the form `<page_id>:section:<order>` and `<page_id>:fragment:<order>`. Character offsets refer to the extracted full-text string. Sections link to fragments; fragments link to their section when one exists. Section offsets point into `pages.jsonl` `full_text`, avoiding a duplicate copy of section text.

The shared standard-library HTML parser preserves inline text runs, inserts boundaries for block elements and independent links/buttons, and ignores script/style/title/template/noscript content. It extracts headings, paragraphs, list items, table cells/headers, quotes, definition entries, captions, links, buttons, preformatted text, and generic uncovered text from arbitrary containers. The canonical model distinguishes atomic fragments from overlapping structural containers and links containers to child fragment IDs. Coverage metrics count non-whitespace Unicode code points and expose uncovered counts/reasons. Zones use observable landmark tags, ARIA roles, and breadcrumb labels/classes; uncertain zones remain `unknown`.

Language and Facts consume the same canonical `CanonicalDocument`/`TextExtraction` objects in the Analyze runner. Lexical and source-token evidence, facts, query matches, links, table cells, and list items retain canonical document spans or direct page-scoped fragment IDs; normalized section token spans carry explicit offset maps. Structure receives the canonical document and reuses section IDs/spans for headings and fragment references while retaining a specialized parser for attributes and structure-specific observations. The specialized parser pass remains a known duplicate HTML traversal; element-order identities map observations back to canonical fragments without searching the text.

## Export contract

Schema version 8 retains the v7 canonical text and publication contracts and adds page-level fragment coverage, atomic/container flags and child-fragment links; source-coordinate references; table/list/media observations; and additive YAKE/fuzzy-overlap research artifacts. `research/keyphrases.jsonl` carries YAKE phrase candidates with exact KWIC occurrence IDs, while `research/keyphrase_status.jsonl` records explicit per-page support/failure status. `statistics/overlaps.jsonl` holds method-tagged exact and RapidFuzz near-duplicate rows. Candidate scores are heuristic, not verified claims or semantic equivalence; unsupported YAKE languages are not analyzed with a generic stopword list. These changes remain additive; existing artifact shapes and fields are preserved. The legacy module-oriented artifacts remain available. Full content is additive evidence; it is not truncated to build corpus statistics or a summary. `analysis.json` identifies a content-addressed immutable generation and checksums; it is atomically replaced last while flat paths remain compatibility copies.

## Current limitations

This model remains a text/evidence layer, not a full DOM. It does not retain complete DOM paths or infer functions such as CTA, authorship, or commercial intent; the research views only surface observed metadata and raw candidate references. Sentence identity is deterministic within lexical blocks, not a standalone sentence artifact. Zones are conservative structural heuristics, not semantic classifications. Chinese, Japanese, Korean, and Thai use dedicated local segmenters; any remaining unsupported unspaced script uses an explicitly labeled grapheme fallback, not linguistic word segmentation. `full_text` remains authoritative, with atomic fragments providing a tested non-overlapping cover of non-whitespace text.

No third-party parser was added; the existing offline Python `HTMLParser` approach is retained to avoid dependency/platform cost and preserve autonomous Analyze operation.
