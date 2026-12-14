import json
from pathlib import Path

import typer
import yaml

from bref.analyze.runner import run_analysis
from bref.fetch.config import load_config as load_fetch_config
from bref.fetch.input import parse_serp_document
from bref.fetch.output import write_fetch_report
from bref.fetch.runner import run_fetch
from bref.serp.client import search_serper_api
from bref.serp.config import load_config
from bref.serp.output import write_report
from bref.serp.runner import run_searches

app = typer.Typer(no_args_is_help=True)


@app.callback()
def root() -> None:
    """Competitor content research CLI."""


@app.command()
def serp(
    config: Path = typer.Option(..., "--config", help="Path to the YAML configuration."),
    output: Path | None = typer.Option(None, "--output", help="Report output directory."),
    location: str | None = typer.Option(None, "--location", help="Default search location."),
    hl: str | None = typer.Option(None, "--hl", help="Default search language."),
    num: int | None = typer.Option(None, "--num", min=1, help="Results per query (default: 30)."),
) -> None:
    """Fetch Google SERP results."""
    try:
        settings = load_config(config, {"output": output, "location": location, "hl": hl, "num": num})
        report = run_searches(settings, search_serper_api)
        report_path = write_report(settings, report, Path.cwd())
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Saved {report['serper_requests']} Serper.dev request(s) to {report_path / 'serp.json'}.")


@app.command()
def fetch(
    input_file: Path = typer.Option(..., "--input", help="Path to the SERP JSON file."),
    config_file: Path = typer.Option(..., "--config", help="Path to the YAML configuration."),
    workers: int | None = typer.Option(None, "--workers", min=1, help="Maximum concurrent browser sessions."),
    attempts: int | None = typer.Option(None, "--attempts", min=1, help="Total attempts per URL."),
) -> None:
    """Fetch rendered pages referenced by a SERP JSON file."""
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


@app.command("analyze")
def analyze_command(
    input_file: Path = typer.Option(..., "--input", help="Path to the Fetch JSON manifest."),
    output: Path | None = typer.Option(None, "--output", help="Analysis artifact directory."),
) -> None:
    """Analyze locally fetched pages and write JSON/JSONL evidence."""
    try:
        manifest_path = run_analysis(input_file, Path.cwd(), output)
    except (OSError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Saved analysis artifacts to {manifest_path}.")


def main() -> None:
    app()
