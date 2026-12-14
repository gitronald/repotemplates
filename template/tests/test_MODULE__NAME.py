"""Tests for PROJECT__NAME."""

from importlib import metadata

import pytest
from typer.testing import CliRunner

from MODULE__NAME.cli import app

runner = CliRunner()


def test_hello() -> None:
    result = runner.invoke(app, ["hello"])
    assert result.exit_code == 0
    assert "Hello from PROJECT__NAME!" in result.output


def test_help_is_plain_text() -> None:
    """Fails in CI when the test workflow no longer sets TERM: dumb.

    typer styles help whenever GITHUB_ACTIONS is set, and the style codes split
    option names. Reproduce with: GITHUB_ACTIONS=true uv run pytest
    """
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "--version" in result.output


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_flag(flag: str) -> None:
    result = runner.invoke(app, [flag])
    assert result.exit_code == 0
    assert result.output == f"PROJECT__NAME {metadata.version('PROJECT__NAME')}\n"


def test_version_flag_is_eager() -> None:
    result = runner.invoke(app, ["--version", "no-such-command"])
    assert result.exit_code == 0
    assert result.output.startswith("PROJECT__NAME ")
