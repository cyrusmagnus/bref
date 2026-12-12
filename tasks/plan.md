# Implementation Plan: SERP V1

Source spec: `spec/SPEC-serp.md`
Capability order: `serp` → `fetch` → `analyze` (`spec/capability-map.md`). This plan covers only `serp`.

## Overview

Set up the Python project with `uv`, implement the SERP-only CLI and YAML contract, query Serper.dev through pages covering the requested rank range, and write a reproducible JSON artifact/report. The API client will be replaceable in tests so verification does not require network access or credentials.

## Architecture Decisions

- Use `uv` for project/environment/dependency management and commit `uv.lock`.
- Keep configuration validation, Serper.dev interaction, and JSON/output handling separate so each can be tested independently.
- Inject or wrap the Serper.dev HTTP client behind a narrow boundary; unit/integration tests use a fake client.
- The configuration takes precedence over conflicting CLI values and emits warnings, as required by the approved spec.
- No retries for Serper.dev; page requests cover `ceil(num_results/10)` pages; these are pagination, not retries.

## Task List

### Phase 1: Foundation
- [x] Task 1: Initialize the `uv` Python package and CLI entry points.
- [x] Task 2: Define and validate the SERP YAML configuration and CLI overrides.

### Checkpoint: Foundation
- [x] `uv run pytest` passes.
- [x] `uv run python -m bref serp --help` works without API credentials.
- [x] Configuration example and precedence behavior implemented and covered by tests.

### Phase 2: SERP flow
- [x] Task 3: Query Serper.dev and normalize per-query results into the agreed artifact shape.
- [x] Task 4: Write report output safely and handle errors with clear CLI messages.

### Checkpoint: SERP flow
- [x] Tests cover multi-cluster queries, pagination, API errors/no retries, report overwrite, and request count.
- [x] End-to-end CLI path works with a fake client and no network access.
- [x] Live Serper.dev test: key authenticated; requested the first 30 positions across 3 page requests; Serper.dev returned 23 organic rows, leaving gaps in page 2.

### Phase 3: Usability
- [x] Task 5: Document configuration, environment setup, commands, and SERP artifact.

### Checkpoint: Complete
- [x] Offline SERP implementation criteria are met.
- [x] `uv run pytest` and `uv run python -m bref serp --help` pass.
- [x] Live Serper.dev access and saved JSON artifact are confirmed; 23 organic rows were returned across 3 pages for the first 30 positions; page 2 contained only 3 rows.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Serper.dev response fields vary by result type | Medium | Preserve the required stable fields and available raw result data; test representative fixture responses. |
| API package naming/version differs from expectations | Medium | Verify the selected official client during dependency setup; pin the resolved version in `uv.lock`. |
| Config-versus-CLI precedence is surprising | Medium | Emit explicit warnings and test the behavior; keep the YAML authoritative as specified. |
| Overwriting a report directory could remove unrelated files | Medium | Restrict replacement to the designated report output directory and test overwrite behavior. |

## Open Questions

- Confirm the proposed command form (`python -m bref serp`) and YAML field names from the spec if they need changes.
- Set the precise JSON field schema against actual Serper.dev fixture/API responses during Task 3; retain the spec's mandatory fields.
