# SERP V1 Task List

## Phase 1: Foundation

### Task 1: Initialize the `uv` Python package and CLI entry points — DONE

**Description:** Establish the package layout, dependency metadata/lockfile, test setup, and top-level/`serp` help commands.

**Acceptance criteria:**
- [x] Project dependencies and entry points are managed by `uv`.
- [x] `uv run python -m bref --help` and `uv run python -m bref serp --help` succeed without an API key.
- [x] A minimal pytest test runs via `uv run pytest`.

**Verification:** Passed `uv sync`, `uv run pytest`, and both help commands.

**Dependencies:** None.

**Files likely touched:** `pyproject.toml`, `uv.lock`, `src/bref/__init__.py`, `src/bref/__main__.py`, `tests/test_cli.py`.

**Estimated scope:** Medium (5 files).

### Task 2: Define and validate the SERP YAML configuration and CLI overrides — DONE

**Description:** Implement the config model/parser, request-level geo/language inheritance, default result count, CLI options and YAML-wins conflict warnings.

**Acceptance criteria:**
- [x] Validates article, clusters, query text and optional settings before any API call.
- [x] Applies global defaults and per-query overrides; defaults to 30 results.
- [x] When CLI conflicts with YAML, YAML wins and a warning is emitted.

**Verification:** Passed `uv run pytest tests/test_config.py tests/test_cli.py -q`.

**Dependencies:** Task 1.

**Files likely touched:** `src/bref/serp/config.py`, `src/bref/serp/cli.py`, `tests/test_config.py`, `config.example.yml`.

**Estimated scope:** Small (4 files).

## Checkpoint: Foundation
- [ ] `uv run pytest` passes.
- [ ] SERP help works without credentials.
- [ ] Review example config and precedence behavior.

## Phase 2: SERP flow

### Task 3: Query Serper.dev and normalize per-query results — DONE

**Description:** Add the Serper.dev HTTP adapter and paginate each query, preserving query identity, geo/language, page data, result positions, URLs, and available source fields.

**Acceptance criteria:**
- [x] Requests pages covering the target rank range (`ceil(num_results/10)`); no automatic retries.
- [x] Preserves required provenance and source fields in the output representation.
- [x] Counts actual Serper.dev calls.

**Verification:** Passed pagination and error/no-retry tests via `uv run pytest tests/test_serp.py -q`; live query requested the first 30 positions across 3 pages; Serper.dev returned 23 organic rows, including only 3 on page 2.

**Dependencies:** Task 2.

**Files likely touched:** `src/bref/serp/client.py`, `src/bref/serp/runner.py`, `src/bref/serp/models.py`, `tests/test_serp.py`.

**Estimated scope:** Small (4 files).

### Task 4: Write report output safely and handle errors — DONE

**Description:** Implement JSON serialization, default safe report naming, output directory replacement, CLI orchestration, and clear nonzero error exits.

**Acceptance criteria:**
- [x] Writes UTF-8 JSON with Unicode preserved and includes actual API call count.
- [x] Uses the configured output or `reports/<safe-first-query>/`; replaces owned report folders without prompting.
- [x] Missing key, invalid config, and Serper.dev errors produce understandable stderr messages and nonzero exit; API errors are not retried.

**Verification:** Passed full offline suite via `uv run pytest -q` (18 tests), including CLI tests with a fake client. Live Serper.dev pagination returned 23 organic rows across 3 pages for the first 30 positions; page 2 returned only 3 rows.

**Dependencies:** Tasks 2 and 3.

**Files likely touched:** `src/bref/serp/output.py`, `src/bref/serp/cli.py`, `src/bref/__main__.py`, `tests/test_output.py`, `tests/test_cli.py`.

**Estimated scope:** Medium (5 files).

## Checkpoint: SERP flow
- [ ] Tests cover multiple clusters, one call per query, API errors/no retries, report overwrite, and request count.
- [ ] CLI path is verifiable without network access or credentials.
- [ ] Human reviews the generated JSON contract.

## Phase 3: Usability

### Task 5: Document configuration, environment, commands, and SERP artifact — DONE

**Description:** Add concise usage documentation matching the implemented CLI and output contract.

**Acceptance criteria:**
- [x] Documents `uv` setup, `SERPAPI_API_KEY`, YAML example, CLI flags and precedence.
- [x] Describes output location, overwrite behavior, request count, and failure behavior.
- [x] Examples are consistent with `--help` and tests.

**Verification:** Checked examples against CLI help and passed `uv run pytest -q`.

**Dependencies:** Task 4.

**Files likely touched:** `README.md` or `docs/serp.md`, `config.example.yml`.

**Estimated scope:** Small (2 files).

## Checkpoint: Complete
- [ ] All SERP spec success criteria are met.
- [ ] `uv run pytest` and `uv run python -m bref serp --help` pass.
- [ ] SERP is reviewed and accepted before work starts on `fetch`.
