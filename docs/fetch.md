# Fetch stage

See the [complete CLI reference](cli.md) for all commands, configuration precedence, and output paths.

Fetch loads rendered pages referenced by a SERP JSON file. It saves the browser's current DOM as HTML without parsing it; extraction and analysis belong to the later `analyze` stage.

## Setup

Install project dependencies with `uv sync`. A current Chrome installation is required. SeleniumBase runs Chrome headlessly and may download the matching ChromeDriver on first use.

## Configuration and command

```yaml
fetch:
  workers: 2
  attempts: 5
```

```powershell
uv run python -m bref fetch --input reports/coffee/serp.json --config config.yml
uv run python -m bref fetch --input reports/coffee/serp.json --config config.yml --workers 1 --attempts 1
uv run python -m bref fetch --help
```

`--input` and `--config` are required. The input is an explicit SERP JSON artifact; Fetch does not rely on the previous command's in-memory state. Defaults are two concurrent browser workers, five total attempts per URL, and a 30-second page-navigation timeout per attempt. CLI values fill YAML settings that are absent; when YAML and CLI conflict, YAML wins and Fetch emits a warning.

Fetch deduplicates exact URLs within one run. It preserves every query, cluster, geo/language, page, and rank relationship for the URL. Only `http` and `https` source URLs are accepted; credentials and obvious local/private or reserved destinations are rejected. V1 does not provide network egress isolation and does not guarantee blocking redirects or subresource requests to local addresses.

Fetch writes HTML under `data/html/` relative to the current project directory, while `fetch.json` is written beside the supplied `serp.json`. Run subsequent stages from the project directory containing `data/html/` so the manifest's relative paths continue to resolve.

## Artifacts

- Rendered HTML is written under `data/html/` in the current project. Filenames are deterministic SHA-256 hashes of the exact source URL; HTML is not embedded in JSON.
- `fetch.json` is written beside the supplied SERP JSON. Each page records source and final URL, relative HTML path, all SERP relationships, status, attempts, and an error type if fetching failed.
- Re-running Fetch loads pages again and replaces the corresponding HTML files and manifest. The input `serp.json` is never modified.
- Page-local failures do not stop remaining pages. Fetch writes the partial manifest and exits nonzero if any page failed after all attempts.

## Verification

Automated tests use fake browser adapters and do not require network access or a real browser:

```powershell
uv run pytest
```
