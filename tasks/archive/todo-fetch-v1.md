# Fetch V1 Task List

## Previous stage closure

SERP V1 was closed at the user's direction to move on. All SERP tasks/checkpoints are considered closed; record the live limitation accurately: the request covered positions 1–30, while Serper.dev returned 23 organic rows across three pages. Fetch will process valid rows that exist and will not invent missing results.

## Phase 0: Resolve the spec's implementation gates

### Task 1: Verify SeleniumBase API, concurrency, and navigation safety — DONE

**Description:** Verify the pinned SeleniumBase version and official browser/session lifecycle, select bounded process-based concurrency, and resolve Fetch spec questions.

**Acceptance criteria:**
- [x] SeleniumBase 4.60.2 and synchronous `DriverContext` are selected from official documentation.
- [x] Two independent synchronous browser sessions ran concurrently on Windows without sharing a WebDriver.
- [x] Page readiness, partial-failure exit code, and the user's accepted initial-URL-only safety boundary are defined in `spec/SPEC-fetch.md`.
- [x] SeleniumBase and compatible pytest versions are pinned using `uv`; lockfile is consistent.
- [x] User authorized `/build` and clarified the accepted V1 network-safety boundary.

**Verification:** Reviewed official source links; `uv sync --locked` passes; live SeleniumBase smoke tests passed.

**Dependencies:** None.

**Files likely touched:** `spec/SPEC-fetch.md`, `pyproject.toml`, `uv.lock`.

**Estimated scope:** Small (3 files).

## Phase 1: CLI and input contract

### Task 2: Add Fetch config and CLI contract

**Description:** Add the standalone `fetch` command with explicit SERP JSON input, config-based settings, and CLI worker/attempt overrides.

**Acceptance criteria:**
- [x] Defaults are 2 workers and 5 total attempts; invalid non-positive values fail before browser launch.
- [x] `fetch --input ... --config ...` and `--help` work; YAML wins over conflicting CLI values and emits a warning.
- [x] Config and CLI tests do not require SeleniumBase or network access.

**Verification:** Focused config/CLI tests and the full test suite pass.

**Dependencies:** Task 1.

**Files likely touched:** `src/bref/fetch/config.py`, `src/bref/__init__.py`, `tests/test_fetch_config.py`, `tests/test_fetch_cli.py`.

**Estimated scope:** Medium (4 files).

### Task 3: Parse SERP JSON and build safe URL/provenance records

**Description:** Convert SERP rows into unique fetch jobs while retaining every source relationship and a deterministic HTML path.

**Acceptance criteria:**
- [x] Malformed input and obvious unsupported/private initial destinations are rejected safely.
- [x] Exact duplicate URLs produce one job while all query/cluster/page/rank relationships remain in the manifest model.
- [x] Raw URL text never becomes a filesystem path; generated paths remain under `data/html/`.

**Verification:** Input tests cover duplicates, malformed documents, unsupported schemes, reserved/local hosts, and private IP literals.

**Dependencies:** Task 1.

**Files likely touched:** `src/bref/fetch/input.py`, `src/bref/fetch/models.py`, `tests/test_fetch_input.py`.

**Estimated scope:** Small (3 files).

### Checkpoint: Input contract

- [x] Tasks 2–3 tests pass.
- [x] SERP input and manifest relationship fields are represented in the implementation and tests.

## Phase 2: Browser capture and bounded workers

### Task 4: Add one SeleniumBase page-capture adapter

**Description:** Implement one headless browser session that navigates a single approved URL and returns rendered HTML plus permitted metadata.

**Acceptance criteria:**
- [x] Navigation/capture is synchronous with a 30-second page-navigation timeout per attempt.
- [x] Adapter owns and closes its browser session reliably, including on exceptions.
- [x] Unit tests inject a fake adapter and never start a real browser.

**Verification:** Browser adapter tests pass; live smoke test against the user-provided URL succeeded.

**Dependencies:** Task 1.

**Files likely touched:** `src/bref/fetch/browser.py`, `tests/test_fetch_browser.py`.

**Estimated scope:** Small (2 files).

### Task 5: Implement bounded concurrent runner, retries, and per-page isolation

**Description:** Run jobs using one isolated synchronous SeleniumBase session per worker; retry each URL up to the configured total attempts and continue after page-local failure.

**Acceptance criteria:**
- [x] No more than configured workers run at once; default is 2 and worker count 1 is sequential.
- [x] A URL gets at most 5 attempts by default, each with a 30-second page-navigation timeout; success/failure and attempts are recorded.
- [x] One failed URL does not cancel other jobs; no WebDriver is shared across workers.

**Verification:** Runner tests pass; a Windows local-server smoke test confirmed two concurrent independent browser sessions.

**Dependencies:** Tasks 2–4.

**Files likely touched:** `src/bref/fetch/runner.py`, `tests/test_fetch_runner.py`.

**Estimated scope:** Small (2 files).

### Checkpoint: Browser flow

- [x] Tasks 4–5 tests pass without external network access.
- [x] Worker count, navigation timeout, retry, and failure isolation match the approved spec.

## Phase 3: Persist results and integrate

### Task 6: Write HTML and manifest without replacing SERP output

**Description:** Persist rendered HTML separately, atomically write `fetch.json` beside the input SERP JSON, and preserve the original SERP artifact.

**Acceptance criteria:**
- [x] HTML files are outside the report folder under `data/html/`; manifest stores relative paths and all SERP relationships.
- [x] Re-fetch updates the URL's HTML, and the writer does not delete or replace `serp.json`.
- [x] Partial failures still produce a truthful manifest; final CLI exit behavior follows the approved spec.

**Verification:** Output tests cover generated paths, atomic writes, unsafe paths, overwrite behavior, and preservation of SERP input.

**Dependencies:** Tasks 3 and 5.

**Files likely touched:** `src/bref/fetch/output.py`, `tests/test_fetch_output.py`, `tests/test_fetch_manifest.py`.

**Estimated scope:** Small (3 files).

### Task 7: Document and manually verify Fetch end-to-end

**Description:** Document the separate Fetch command and run a bounded SeleniumBase smoke test on URLs from the existing SERP artifact.

**Acceptance criteria:**
- [x] Documentation describes input, settings, concurrency, timeout/retries, HTML location, manifest, and partial failures.
- [x] End-to-end run against `reports/gry-casino/serp.json` produced HTML files and `fetch.json`; 22 of 23 returned URLs succeeded.
- [x] Full offline test suite and CLI help pass.

**Verification:** `uv run pytest -q` (56 passed); Fetch CLI help; live SeleniumBase smoke tests. Full SERP fetch used 2 workers and 5 attempts; rank 24's Google redirect timed out all 5 attempts.

**Dependencies:** Tasks 2–6.

**Files likely touched:** `docs/fetch.md`, `config.example.yml`, `tests/test_fetch_cli.py`.

**Estimated scope:** Small (3 files).

### Checkpoint: Complete

- [x] Fetch V1 success criteria pass, including the approved partial-failure policy and initial-URL validation boundary.
- [x] `uv run pytest` and Fetch CLI help pass.
- [ ] Human reviews and accepts the manifest before work starts on `analyze`.
