import typer

app = typer.Typer(no_args_is_help=True)
serp_app = typer.Typer(no_args_is_help=True)


@serp_app.callback()
def serp(
    config: str = typer.Option(..., "--config", help="Path to the YAML configuration."),
) -> None:
    """Fetch Google SERP results."""


app.add_typer(serp_app, name="serp")


def main() -> None:
    app()
