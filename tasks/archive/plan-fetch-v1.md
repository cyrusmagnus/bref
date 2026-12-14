# Implementation Plan: Fetch V1

Source spec: `spec/SPEC-fetch.md`
Capability order: `serp` → `fetch` → `analyze` (`spec/capability-map.md`). This plan covers only `fetch`.

## SERP closure

SERP V1 is closed at the user's direction so work can move to `fetch`. The live request asked for the first 30 positions; Serper.dev returned 23 organic rows across pages 1–3. This limitation is recorded, not represented as 30 successful results. The Fetch stage consumes whatever valid SERP rows are present.

## Overview

Implement a standalone `fetch` command that reads an explicit SERP JSON, deduplicates exact URLs while retaining every query/cluster/rank relationship, captures rendered HTML through SeleniumBase, and writes a `fetch.json` beside the input. HTML files live separately under `data/html/`. Use at most two synchronous SeleniumBase sessions concurrently by default; workers and per-URL attempt count are configurable.

## Architecture Decisions

- Preserve the input SERP JSON. The Fetch command must not call the SERP report writer, which replaces an owned report directory.
- Keep `src/bref/fetch/` isolated into config/input validation, browser adapter, runner, and manifest/output boundaries.
- Use a bounded `ProcessPoolExecutor`; each process creates and owns its synchronous SeleniumBase session. Never share a WebDriver between workers. SeleniumBase `4.60.2` `DriverContext` lifecycle was verified against its official source, and a Windows smoke test confirmed two independent sessions concurrently.
- Default to 2 workers, 5 total attempts per unique URL, and a 30-second browser page-navigation timeout per attempt. YAML wins over conflicting CLI flags, with a warning, following project convention.
- Save the rendered DOM as a separate `.html` file. Use a deterministic collision-safe filename derived from the exact URL; re-fetch and replace that URL's HTML on a later run.
- The manifest keeps one page record per unique URL plus all originating SERP relationships. Record successful and failed URLs; continue after a page exhausts attempts.
- Validate initial URLs as HTTP(S) and reject obvious local/private or reserved destinations. Per the user's decision, V1 does not add network egress isolation or claim to block redirects/subresources to local addresses.
- No HTTP-client fallback, page parsing, content analysis, or external AI service in this stage.

## Task List

### Phase 0: Resolve the spec's implementation gates

- [x] Task 1: Verify SeleniumBase version/API, concurrency and navigation safety
  - Official GitHub tag `v4.60.2` documents synchronous `Driver`/`DriverContext`; `DriverContext` closes the browser on exit. SeleniumBase `pytest -n` is test-runner parallelism, not a standalone CLI fetch API.
  - Selected `ProcessPoolExecutor`: each process creates its own `DriverContext`. A Windows smoke test confirmed two independent sessions concurrently.
  - Defined DOM readiness, partial-failure exit behavior, and the user's accepted initial-URL-only network-safety boundary in `SPEC-fetch.md`.
  - Pinned SeleniumBase and its exact pytest compatibility through `uv`; verified `uv sync --locked`.

### Checkpoint: Design approved

- [x] SeleniumBase API and package version are backed by official documentation.
- [x] URL safety boundary, page readiness, and partial-failure exit behavior are explicit in the spec.
- [x] The user authorized `/build` and clarified the accepted V1 network-safety boundary.

### Phase 1: CLI and input contract

- [ ] Task 2: Add Fetch configuration and CLI options
  - Add `fetch.workers` and `fetch.attempts` validation, defaults, and `fetch --input ... --config ...` command options.
  - Preserve the project's YAML-over-CLI precedence and warning behavior.
  - Verify invalid values fail before browser startup.

- [ ] Task 3: Parse SERP input and build URL/provenance records
  - Validate the expected `searches`/`results` JSON shape and accepted URL schemes/hosts.
  - Deduplicate exact URL strings once per run while retaining all cluster/query/page/rank relationships.
  - Derive deterministic safe HTML paths without using raw URLs as filesystem paths.

### Checkpoint: Input contract

- [ ] Config and CLI tests cover defaults, overrides, conflicts, and invalid values.
- [ ] Fixture tests cover malformed SERP JSON, URL rejection, repeated URLs, and provenance preservation.

### Phase 2: Browser capture and bounded workers

- [ ] Task 4: Implement a single SeleniumBase capture adapter
  - Start an isolated headless session, navigate to one URL with the 30-second page-navigation timeout, and return rendered page source plus allowed metadata.
  - Keep the adapter injectable so unit tests use a fake and do not start a browser.

- [ ] Task 5: Implement bounded concurrent fetch and per-URL retries
  - Run synchronous capture jobs through independent sessions, capped at configured workers (default 2).
  - Retry a URL up to the configured total attempts; a page failure must not cancel unrelated URLs.
  - Collect status, attempt count, error type, requested/final URL, HTML path, and source relationships for every unique URL.

### Checkpoint: Browser flow

- [ ] Fake-adapter tests verify timeout/retry behavior, page isolation, worker bound, and continuation after failures.
- [ ] No SeleniumBase session is shared across workers; local parallel execution is validated with the supported lifecycle.

### Phase 3: Persist results and integrate

- [ ] Task 6: Write HTML and `fetch.json` without replacing SERP output
  - Save HTML outside the report directory under `data/html/`.
  - Atomically write the manifest beside the input SERP JSON as `fetch.json`; never embed HTML in JSON.
  - Preserve the input `serp.json` and update URL HTML files on a subsequent fetch run.

- [ ] Task 7: Document and manually verify the Fetch command
  - Document config, CLI, worker behavior, retries, timeout, manifest, and partial-failure semantics.
  - Run the test suite and a bounded live SeleniumBase check; verify HTML and manifest paths without exposing unrelated local files.

### Checkpoint: Complete

- [ ] `uv run pytest` and `uv run python -m bref fetch --help` pass.
- [ ] A live run saves rendered HTML and a matching manifest; duplicate source rows map to one capture while retaining all relationships.
- [ ] Partial failures are represented accurately and do not discard successful captures.
- [ ] Human reviews the Fetch manifest contract before starting `analyze`.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| SeleniumBase sessions are not safe to share across threads | High | One session per worker; verify official lifecycle and use processes instead if required. |
| Browser navigation follows a redirect or subresource to a private address | Accepted V1 limitation | Reject obvious local/private initial URLs; document that V1 has no network egress isolation and does not block later browser requests. |
| Dynamic pages continue changing after initial load | Medium | Verify SeleniumBase readiness behavior; use the 30-second cap and avoid arbitrary fixed sleeps unless approved. |
| Browser startup consumes substantial RAM/CPU | Medium | Default to two workers; validate positive worker count and allow a lower value, including 1. |
| One site's timeout/retry storm delays the run | Medium | Five total attempts per URL with a 30-second page-navigation timeout; continue unrelated pages and report failures. |
| SERP result rows are fewer than requested | Low | Fetch every valid row present; do not fabricate missing results or fail the stage solely for SERP shortfall. |

## Open Questions

- No implementation blockers remain. Review the generated manifest contract before beginning the next capability, `analyze`.
