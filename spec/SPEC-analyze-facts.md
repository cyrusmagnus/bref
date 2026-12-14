# Spec: `analyze-facts` — Analyze V1 module

Status: implemented with standard-library patterns and Dateparser 1.5.1
Capability: `analyze-facts` in `spec/capability-map.md`
Release: one Analyze V1; this module boundary is not a separate release.

## Objective

Produce deterministic, source-linked **fact candidates** from each analyzed page so a human or downstream module can inspect evidence. A candidate is an observation in page content, not a verified fact. Preserve exact source text and nearby context; do not decide whether a statement is true or infer missing meaning. Normalize only simple unambiguous numeric values and strictly valid ISO `YYYY-MM-DD` dates; locale-dependent or ambiguous date strings remain raw.

This module runs locally on already-fetched HTML. It does not browse, call an LLM, or modify source artifacts.

## Tech Stack

- Python 3.12+, `uv`, immutable typed records, and `IngestedPage`, `StructurePage`, and `LanguagePage` inputs.
- Read page text from in-memory source HTML because `StructurePage` intentionally does not contain general body text. Extract locally; never emit full page text.
- Use standard-library surface patterns for numbers/prices/quantities/quotes and reviewed Dateparser 1.5.1 `search_dates()` for locale-aware date/time span candidates when page language is supported. Fix `RELATIVE_BASE`; Dateparser contributes exact raw spans only. Normalize a date only when its raw source is a valid ISO `YYYY-MM-DD` string; reject impossible ISO dates and leave other date formats unnormalized. Runtime analysis is offline.
- Evidence categories are observed numeric/date-time/price/currency/quantity-unit spans and explicitly quoted text. Generic unquoted propositions are out of scope; do not infer them.

## Commands

Target verification commands:

```text
uv run pytest tests/test_analyze_facts.py -q
uv run pytest -q
```

The module returns records to the Analyze pipeline. It does not add a CLI command or write artifacts; `analyze` and `analyze-export` own orchestration and output under `reports/<query>/analysis/`.

## Inputs and Outputs

Input: corresponding `IngestedPage`, `StructurePage`, and optional `LanguagePage` records paired by `page_id`. The CLI passes language results for locale-aware date spans; direct callers may omit them and still get conservative surface-pattern candidates. Preserve input order and all page/SERP/Fetch provenance.

Output: exactly one immutable fact-analysis record per input page, including failed Fetch and upstream ingestion-error records. Failed or unreadable pages remain represented with no fabricated candidates.

Candidate evidence fields:

- Page identity and provenance copied unchanged (including page ID, source relationships, Fetch status and errors).
- A candidate kind identifying the observed expression category (numeric, numeric range, date/time, price/currency, percentage, quantity/unit, duration, phone, or quote). UZS and common Uzbek sum spellings are recognized; phone spans take precedence over their internal digit sequences.
- Exact raw observed text span, preserved without rewriting, plus separate optional normalized fields. For a quote longer than 240 Unicode code points, emit its first 240-code-point excerpt and set `text_truncated`; do not serialize an unbounded quote/body block.
- Bounded surrounding text context of at most 240 Unicode code points containing the emitted candidate text as it appeared in the page; set `context_truncated` when the context excerpt is incomplete.
- Section/heading reference and document order when recoverable from the local HTML/structure input.
- Candidate extraction method (`surface_pattern`, `locale_dateparser`, or `visible_quote`) and page-level operation status sufficient to distinguish unavailable/unsupported locale-date processing.
- Page-local extraction errors; one malformed page must not abort unrelated pages.

This module emits only bounded candidate contexts; the canonical document evidence layer separately stores full extracted text. Retain each occurrence in source order; do not merge repetitions or deduplicate candidates in this module.

## Project Structure

```text
src/bref/analyze/facts.py       → local candidate records and extraction
src/bref/analyze/ingest.py      → source HTML and page/SERP provenance
src/bref/analyze/structure.py   → headings, blocks and structure provenance
 tests/test_analyze_facts.py    → offline fixtures and extraction tests
reports/<query>/analysis/       → persisted later by analyze-export
```

## Code Style

Use immutable typed records, deterministic document order, and explicit status values. Store evidence exactly as observed; do not coerce ambiguous strings to dates, prices, or quantities. Keep extraction separate from validation and interpretation.

The implementation uses immutable `FactCandidate` records with raw `text`, bounded `context`, canonical source IDs/spans, extraction method, and conservative normalized-value fields. Simple unambiguous numbers, ranges, percentages, quantities/durations, explicit currency codes, and strictly valid ISO dates are normalized; ambiguous separators, numeric dates, and currency symbols remain flagged and are not guessed. Raw text is always preserved.

## Testing Strategy

All tests are offline and use small local HTML/text fixtures. Cover:

- One output per input page in original order, preserving exact page/source/Fetch provenance.
- Failed Fetch, missing HTML, and upstream errors remain represented without fabricated candidates.
- Candidate evidence for numbers, ranges, dates/times, prices including Uzbek sum, percentages, quantities/durations, phones, and quotes; simple values and valid ISO dates normalize conservatively, while ambiguous date formats, separators, and currency symbols remain raw and flagged.
- Exact source span or explicitly marked bounded quote excerpt and context; candidate truncation does not itself mark a successful surface-pattern analysis as partial.
- Document order, repeated occurrences, and heading/section association where available.
- Malformed HTML or candidate-like text on one page does not discard other pages.
- No network, browser, model download, LLM/external AI, or input artifact modification.

## Boundaries

- **Always:** Preserve provenance and input order; return candidates as unverified evidence; retain the exact observed string and context; isolate page-local errors; process only local HTML; explicitly represent unavailable extraction.
- **Ask first:** Add dependencies beyond Dateparser; infer locale-dependent dates or ambiguous currencies/units; verify claims against outside sources; add semantic/LLM extraction; include general unquoted claims.
- **Never:** Label a candidate as true solely because it was extracted; invent missing values, units, dates, citations, or source relationships; call the network or external AI; silently discard failed pages. Full extracted text is stored only by the canonical document evidence layer.

## Success Criteria

1. Every input page yields exactly one ordered output record with identity, provenance, and Fetch outcome preserved.
2. Each emitted candidate points to exact observed text or an explicitly marked quote excerpt and bounded source context; it is never represented as verified truth.
3. Normalization preserves raw values, returns explicit ambiguity/status, and never fills in missing currency or units; ambiguous numeric interpretations are not normalized.
4. Candidate ordering is deterministic, and page-local failures do not abort unrelated pages.
5. Fact rows remain bounded and reference the canonical full-text evidence; source HTML and input artifacts remain unchanged.
6. Tests pass without network access, browser startup, model downloads, or external AI.
7. Dateparser 1.5.1 was selected from the reviewed candidates under the user's direct instruction to proceed without further approval; its output contributes bounded raw spans only. Date normalization is limited to strict ISO dates validated by the standard library.

## Out of Scope

Truth verification, source credibility scoring, locale-dependent date inference, semantic inference, generic fact summarization, cross-page reconciliation, external search, LLM extraction, corpus statistics, and final report writing.

## Resolved Decisions

1. Generic unquoted propositions remain excluded; the module extracts only observed spans.
2. Candidate taxonomy includes numeric, numeric range, date/time, price/currency, percentage, quantity/unit, duration, phone, and quotes; ambiguous values stay raw with explicit status.
3. Context and quote excerpts are bounded at 240 Unicode code points with truncation flags.
4. Dateparser is used only to locate raw locale-aware date spans with the detected page language; parsed values are discarded.
