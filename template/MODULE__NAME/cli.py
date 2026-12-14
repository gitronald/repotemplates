"""PROJECT__NAME CLI."""

from importlib import metadata
from typing import Annotated

import typer

app = typer.Typer(help="PROJECT__NAME")


def _version() -> str:
    try:
        return metadata.version("PROJECT__NAME")
    except metadata.PackageNotFoundError:
        return "0+unknown"


def _version_callback(value: bool) -> None:
    """Print `PROJECT__NAME X.Y.Z` on one plain line and exit.

    Eager, so it answers before any other option or argument is read.
    """
    if value:
        typer.echo(f"PROJECT__NAME {_version()}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show the installed PROJECT__NAME version and exit.",
        ),
    ] = False,
) -> None:
    """PROJECT__NAME"""


@app.command()
def hello() -> None:
    """Say hello."""
    print("Hello from PROJECT__NAME!")
