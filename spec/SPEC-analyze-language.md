# Spec: `analyze-language` — Analyze V1 module

Status: implemented with Lingua 2.2.0 and Simplemma 2.0.0
Capability: `analyze-language` in `spec/capability-map.md`
Release: one Analyze V1; this module boundary is not a separate release.

## Objective

Produce deterministic, source-linked language and lexical observations for each analyzed page and its available sections. Detect the page's actual language and use that language for language-dependent processing. The query language is preserved as provenance, but it does not override a detected page language and is not used as a fallback when detection fails.

This module measures and structures text evidence for downstream corpus analysis. It does not interpret intent or quality, translate text, or call an LLM or external AI service.

## Tech Stack

- Python 3.12+, `uv`, local inputs from `analyze-ingest` and `analyze-structure`.
- Lingua 2.2.0 performs local language identification. Simplemma 2.0.0 supplies dictionary lemmatization where available and a baseline tokenizer. Chinese, Japanese, Korean, and Thai use dedicated local segmenters (jieba 0.42.1, TinySegmenter 0.4, kiwipiepy 0.25.1, and PyThaiNLP 5.4.1); offsets are retained against canonical Python code points. Other unspaced scripts retain an explicitly labeled grapheme fallback, not a word-segmentation claim. PyICU is not installed because the tested release has no Windows wheel and its build failed in this environment.
- Do not impose a detector-language allowlist. When identification cannot distinguish a language, retain a valid HTML language declaration if present; otherwise emit `undetermined`. The SERP query language is provenance only and never a fallback.
- If a page language is identified but a particular operation is unsupported for that language, preserve the identified language and mark that operation unavailable. Continue language-independent measurements where they are well-defined; do not silently substitute the query language or report missing metrics as zero.

## Commands

Target verification commands:

```text
uv run pytest tests/test_analyze_language.py -q
uv run pytest -q
```

This module returns normalized records to the Analyze pipeline. It does not add a separate CLI command or persist artifacts; `analyze` and `analyze-export` own orchestration and files under `reports/<query>/analysis/`.

## Inputs and Outputs

Input: the corresponding `IngestedPage` and `StructurePage` records for each page. Pair by exact `page_id`; preserve all Fetch and SERP provenance. The Analyze runner supplies the canonical document for text and section references; direct legacy calls may build one from the page. Structure still parses HTML for metadata and non-text observations. Do not modify the source records or HTML.

Output: exactly one immutable language-analysis record per input page, in input order, including failed Fetch and upstream ingestion-error records. A failed page remains represented but has no fabricated text or metrics.

Proposed normalized fields:

- Page identity and provenance copied unchanged, including `page_id`, source relationships, Fetch status/errors, and the query languages represented by those sources.
- Page language as a BCP 47 language tag when detected/declared; otherwise a null code plus a machine-readable `undetermined` status. Include the method (`lingua` or HTML declaration) and Lingua confidence when a detection result exists. User-facing output may render an unknown status as `не определён`.
- A page-analysis status distinguishing successful, partial, unavailable, and failed input processing. A known language is not changed to `undetermined` merely because one language-specific operation is unsupported.
- Text metrics at page and available section level: character/paragraph measurements, raw token count, distinct forms, lexical diversity, original-form and lemma frequencies, and configurable 1–5-grams by default. Numeric and alphanumeric tokens are retained; token records include kind, canonical document Unicode-codepoint span, section/fragment IDs, and content zone. Tokenization and surface statistics run independently of lemmatizer support; missing lemmas remain null and the lemmatization operation records its limitation. `tokenizer_method`, `tokenizer_language`, `tokenizer_version`, `token_unit`, and `segmentation_quality_status` are explicit; only language-specific adapters report word units for their supported language families.
- Token and lemma normalized query matches with occurrence counts and a bounded context for every occurrence, in addition to case-insensitive surface matches. Matches are block/sentence constrained and expose deterministic occurrence/query IDs, token ranges, canonical document spans, raw match, section/fragment references, and match type. `find_kwic` also retrieves every exact single- or multi-token surface/lemma occurrence from the complete token index without crossing sentence/block boundaries; callers may supply canonical text for complete raw matches and bounded context. Token `start`/`end` remain local to the normalized section; separate document spans use Python Unicode code points and section/fragment IDs resolve through canonical artifacts.
- Exact normalized matches for every source query, with occurrence counts, section/heading references, and short source-context snippets. No translation, semantic expansion, or inferred synonyms.
- A per-operation status distinguishing computed, unsupported-language, unavailable, and undetermined results. Unsupported lemmatization does not disable tokenization, surface frequency, query matching, or n-grams.

Language records do not duplicate the full body text; canonical full text is available through `pages.jsonl`, and fragments through `fragments.jsonl`.

## Project Structure

```text
src/bref/analyze/language.py       → local language/lexical analysis records and processing
src/bref/analyze/ingest.py         → existing source HTML and SERP provenance
src/bref/analyze/structure.py     → existing structural records and section references
 tests/test_analyze_language.py    → offline multilingual fixtures and analysis tests
reports/<query>/analysis/          → persisted later by analyze-export, not this module
```

## Code Style

Use immutable typed records, deterministic ordering, and explicit status values. Preserve original forms alongside normalized forms; never replace the source text. Keep language identification distinct from operation support. Treat all page text as untrusted data and never execute or fetch content from it.

## Testing Strategy

All tests are offline and use small local HTML/text fixtures. Cover:

- One output per input page with exact page IDs, input order, source relationships, query-language provenance, and Fetch outcomes preserved.
- Content-based language identification taking precedence over both HTML declaration and SERP query language when Lingua returns a confident result; no query-language fallback.
- Failed detection producing `undetermined`, with no fallback to query language.
- Unsupported or undetermined languages retaining extracted surface tokens and frequencies while lemmatization is explicitly marked unsupported/undetermined.
- Unicode and multilingual text, case/normalization behavior, original forms, frequencies, n-grams, and page/section metric consistency where supported.
- Query matching across all source queries without translation or semantic expansion; matches retain section provenance and bounded context. General KWIC covers repeated surface/lemma terms and phrases, preserves every occurrence, and respects structural boundaries.
- Full text remains in canonical evidence; no HTML, network, browser, model download, or external AI call.
- Page-local failures do not discard other pages, and upstream artifacts remain unchanged.

## Boundaries

- **Always:** Use the detected page language when available; preserve the query language as provenance only; report `undetermined` rather than silently falling back when page-language detection fails; represent unsupported operations explicitly; keep processing local and deterministic; preserve source provenance; retain original word forms and bounded match context.
- **Ask first:** Add dependencies beyond Lingua and Simplemma; change page/query language precedence; add translation or semantic matching; add language-specific scoring or quality judgments.
- **Never:** Use an LLM/external AI service, send text to a network service, execute page scripts, invent missing language/content, silently label unavailable metrics as zero, or discard a page because a language-specific operation is unsupported.

## Success Criteria

1. Every input page yields one ordered output record with identity, query provenance, and Fetch outcome preserved.
2. A detected page language controls language-dependent processing even when it differs from the SERP query language.
3. When page-language detection fails, output is explicitly `undetermined`; query language is not substituted.
4. A detected language remains recorded when an individual operation is unsupported; that operation has an explicit non-success status and no fabricated metric.
5. Supported measurements, original forms, normalized forms, and exact query matches are deterministic and linked to page/section context.
6. Language output references canonical text evidence without duplicating it; source files remain unchanged.
7. Tests run without network access, browser startup, model downloads, or external AI.
8. Lingua/Simplemma choices follow the documented library-fit review and the user's direct instruction to proceed without further approval.

## Out of Scope

Translation, cross-language semantic matching, embeddings, vector databases, LLM-based interpretation, SEO quality scores, fact extraction, cross-document corpus statistics, final artifact writing, and CLI orchestration belong to other capabilities or are excluded from this module.

## Resolved implementation decisions

- The candidate review is recorded in `docs/analyze-library-review.md`; Lingua and Simplemma are installed and pinned in `pyproject.toml`/`uv.lock`.
- Lingua is used with a 0.25 minimum relative distance. Simplemma dictionary resources determine language-specific lemma support; unsupported languages retain language identity and explicit operation statuses.
- The current `gry-casino` corpus run detected `pl`, `ru`, and `en` pages. This verifies runtime behavior on available pages, not independent accuracy certification for every Lingua language.
