import json
from pathlib import Path
from typing import Literal

import typer
import yaml

from bref.analyze.config import load_analysis_config
from bref.analyze.runner import run_analysis
from bref.fetch.config import load_config as load_fetch_config
from bref.fetch.input import parse_serp_document
from bref.fetch.output import write_fetch_report
from bref.fetch.runner import run_fetch
from bref.serp.client import search_serper_api
from bref.serp.config import load_config
from bref.serp.output import write_report
from bref.serp.runner import run_searches

app = typer.Typer(
    no_args_is_help=True,
    help=(
        "Local-first competitor-content research pipeline. Run SERP, fetch, then analyze; "
        "each stage consumes an explicit file from the previous stage."
    ),
)


@app.callback()
def root() -> None:
    """Collect search results, fetch pages, and publish source-linked analysis reports."""


@app.command(
    epilog=(
        "Examples:\n"
        "  uv run bref serp --config config.yml\n"
        "  uv run bref serp --config config.yml --location us --hl en --num 20"
    )
)
def serp(
    config: Path = typer.Option(
        ..., "--config", help="YAML file with article, clusters, queries, and search defaults."
    ),
    output: Path | None = typer.Option(
        None, "--output", help="Report directory; YAML output takes precedence when configured."
    ),
    location: str | None = typer.Option(
        None, "--location", help="Default Google country code (for example, us or gb)."
    ),
    hl: str | None = typer.Option(
        None, "--hl", help="Default Google interface language code (for example, en or ru)."
    ),
    num: int | None = typer.Option(
        None, "--num", min=1, help="Target organic results per query (default: 30)."
    ),
) -> None:
    """Collect organic Google results from Serper.dev and write serp.json.

    Search queries and clusters come from YAML. The SERPER_API_KEY environment
    variable is required. YAML values take precedence over conflicting options.
    """
    try:
        settings = load_config(config, {"output": output, "location": location, "hl": hl, "num": num})
        report = run_searches(settings, search_serper_api)
        report_path = write_report(settings, report, Path.cwd())
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Saved {report['serper_requests']} Serper.dev request(s) to {report_path / 'serp.json'}.")


@app.command(
    epilog=(
        "Examples:\n"
        "  uv run bref fetch --input reports/sample/serp.json --config config.yml\n"
        "  uv run bref fetch --input reports/sample/serp.json --config config.yml --workers 1"
    )
)
def fetch(
    input_file: Path = typer.Option(
        ..., "--input", help="Explicit input artifact: the SERP JSON file."
    ),
    config_file: Path = typer.Option(
        ..., "--config", help="YAML file with fetch.workers and fetch.attempts."
    ),
    workers: int | None = typer.Option(
        None, "--workers", min=1, help="Concurrent headless Chrome sessions (default: 2)."
    ),
    attempts: int | None = typer.Option(
        None, "--attempts", min=1, help="Total fetch attempts per URL (default: 5)."
    ),
) -> None:
    """Fetch SERP URLs with headless Chrome and write HTML plus fetch.json.

    HTML is saved under data/html/ in the current project; fetch.json is placed
    beside the input SERP file. YAML fetch settings take precedence over CLI
    values. Per-page failures are recorded and do not stop other pages.
    """
    try:
        settings = load_fetch_config(config_file, {"workers": workers, "attempts": attempts})
        with input_file.open(encoding="utf-8") as file:
            document = json.load(file)
        jobs = parse_serp_document(document)
        results = run_fetch(jobs, settings)
        manifest_path = write_fetch_report(input_file, results, Path.cwd())
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from None

    success_count = sum(result.status == "success" for result in results)
    failure_count = len(results) - success_count
    typer.echo(f"Saved {success_count}/{len(results)} page(s) to {manifest_path}.")
    if failure_count:
        raise typer.Exit(1)


@app.command(
    "analyze",
    epilog=(
        "Examples:\n"
        "  uv run bref analyze --input reports/sample/fetch.json\n"
        "  uv run bref analyze --input reports/sample/fetch.json --report-mode full\n"
        "  uv run bref analyze --input reports/sample/fetch.json --report-mode full --include-cooccurrences"
    ),
)
def analyze_command(
    input_file: Path = typer.Option(
        ..., "--input", help="Explicit input artifact: the Fetch JSON manifest."
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        help=(
            "AI mode: packet destination. Full mode: full-artifact destination; its AI packet "
            "still goes beside fetch.json."
        ),
    ),
    config_file: Path | None = typer.Option(
        None, "--config", help="Optional YAML file; reads analysis.report_mode only."
    ),
    report_mode: Literal["ai", "full"] | None = typer.Option(
        None,
        "--report-mode",
        help="ai (default): curated packet only; full: all report artifacts plus the AI packet.",
    ),
    include_cooccurrences: bool = typer.Option(
        False,
        "--include-cooccurrences",
        help="Compute expensive token-pair statistics in full mode; skipped in ai mode.",
    ),
    skip_cooccurrences: bool = typer.Option(
        False,
        "--skip-cooccurrences",
        help="Legacy opt-out; when set, skip token-pair statistics even if include is set.",
    ),
) -> None:
    """Analyze local Fetch HTML and publish an AI packet or the full report.

    This command makes no network requests. AI mode is the default and writes
    ai-report/ beside fetch.json. Full mode writes analysis/ plus ai-report/.
    Co-occurrences are expensive and are computed only in full mode when
    --include-cooccurrences is explicitly set.
    """
    try:
        settings = load_analysis_config(config_file, report_mode)
        manifest_path = run_analysis(
            input_file,
            Path.cwd(),
            output,
            progress=lambda message: typer.echo(message, err=True),
            skip_cooccurrences=skip_cooccurrences or not include_cooccurrences,
            report_mode=settings.report_mode,
        )
    except (OSError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from None
    label = "AI-ready" if settings.report_mode == "ai" else "full"
    typer.echo(f"Saved {label} report to {manifest_path}.")
    if settings.report_mode == "full":
        typer.echo(f"Saved AI-ready packet to {input_file.parent / 'ai-report'}.")


def main() -> None:
    app()
