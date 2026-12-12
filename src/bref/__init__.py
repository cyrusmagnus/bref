from pathlib import Path

import typer
import yaml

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


def main() -> None:
    app()
