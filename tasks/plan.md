# Implementation Plan: SERP V1

Source spec: `spec/SPEC-serp.md`
Capability order: `serp` → `fetch` → `analyze` (`spec/capability-map.md`). This plan covers only `serp`.

## Overview

Set up the Python project with `uv`, implement the SERP-only CLI and YAML contract, query SerpApi once per configured search query, and write a reproducible JSON artifact/report. The API client will be replaceable in tests so verification does not require network access or credentials.

## Architecture Decisions

- Use `uv` for project/environment/dependency management and commit `uv.lock`.
- Keep configuration validation, SerpApi interaction, and JSON/output handling separate so each can be tested independently.
- Inject or wrap the SerpApi client behind a narrow boundary; unit/integration tests use a fake client.
- The configuration takes precedence over conflicting CLI values and emits warnings, as required by the approved spec.
- No retries for SerpApi; one service call per configured query.

## Task List

### Phase 1: Foundation
- [ ] Task 1: Initialize the `uv` Python package and CLI entry points.
- [ ] Task 2: Define and validate the SERP YAML configuration and CLI overrides.

### Checkpoint: Foundation
- [ ] `uv run pytest` passes.
- [ ] `uv run python -m bref serp --help` works without API credentials.
- [ ] Review the configuration example and precedence behavior.

### Phase 2: SERP flow
- [ ] Task 3: Query SerpApi and normalize per-query results into the agreed artifact shape.
- [ ] Task 4: Write report output safely and handle errors with clear CLI messages.

### Checkpoint: SERP flow
- [ ] Tests cover multi-cluster queries, one call per query, API errors/no retries, report overwrite, and request count.
- [ ] End-to-end CLI path works with a fake client and no network access.
- [ ] Review generated JSON contract before proceeding.

### Phase 3: Usability
- [ ] Task 5: Document configuration, environment setup, commands, and SERP artifact.

### Checkpoint: Complete
- [ ] All spec success criteria are met.
- [ ] `uv run pytest` and `uv run python -m bref serp --help` pass.
- [ ] SERP module is ready for human review; do not begin `fetch` until SERP is accepted.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| SerpApi response fields vary by result type | Medium | Preserve the required stable fields and available raw result data; test representative fixture responses. |
| API package naming/version differs from expectations | Medium | Verify the selected official client during dependency setup; pin the resolved version in `uv.lock`. |
| Config-versus-CLI precedence is surprising | Medium | Emit explicit warnings and test the behavior; keep the YAML authoritative as specified. |
| Overwriting a report directory could remove unrelated files | Medium | Restrict replacement to the designated report output directory and test overwrite behavior. |

## Open Questions

- Confirm the proposed command form (`python -m bref serp`) and YAML field names from the spec if they need changes.
- Set the precise JSON field schema against actual SerpApi fixture/API responses during Task 3; retain the spec's mandatory fields.
