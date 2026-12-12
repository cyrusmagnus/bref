from pathlib import Path

import typer

from bref.serp.config import load_config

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
    load_config(config, {"output": output, "location": location, "hl": hl, "num": num})


def main() -> None:
    app()
