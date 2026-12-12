"""The scaffold's tests under GitHub Actions' environment.

typer styles `--help` whenever GITHUB_ACTIONS is set. The template's test
workflow sets a variable that turns the styling off, and the scaffold's sample
test reads help text so a workflow that lost the variable fails at once.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from repotemplates import paths

NAME = "demo-pkg"
MODULE = "demo_pkg"
FORCING = ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS")


def workflow_env() -> dict[str, str]:
    """The literal variables in the template test workflow's job `env:` block."""
    text = (paths.template_root() / ".github/workflows/test.yml").read_text()
    block = re.search(r"^    env:\n((?:      .*\n)+)", text, re.MULTILINE)
    assert block is not None
    pairs = re.findall(r"^      ([A-Za-z_]+): ([^$\n]+)$", block.group(1), re.MULTILINE)
    return {key: value.strip().strip('"') for key, value in pairs}


@pytest.fixture(scope="module")
def scaffold(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The shipped template with its placeholders filled in, as init.sh does."""
    repo = tmp_path_factory.mktemp("scaffold") / NAME
    shutil.copytree(paths.template_root(), repo)
    for path in sorted(repo.rglob("*MODULE__NAME*"), reverse=True):
        path.rename(path.with_name(path.name.replace("MODULE__NAME", MODULE)))
    for path in repo.rglob("*"):
        if path.is_file():
            text = path.read_text()
            filled = (
                text.replace("MODULE__NAME", MODULE)
                .replace("PROJECT__NAME", NAME)
                .replace("TEMPLATE_VERSION", paths.version())
            )
            if filled != text:
                path.write_text(filled)
    return repo


def run_tests(repo: Path, extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in FORCING}
    env.pop("VIRTUAL_ENV", None)
    env.pop("UV_PYTHON", None)
    env.update(extra)
    return subprocess.run(
        ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )


def test_workflow_sets_a_plain_terminal() -> None:
    assert workflow_env() == {"TERM": "dumb"}


def test_scaffold_tests_pass_under_the_workflow_env(scaffold: Path) -> None:
    result = run_tests(scaffold, {"GITHUB_ACTIONS": "true", **workflow_env()})
    assert result.returncode == 0, result.stdout + result.stderr


def test_help_assertion_fails_without_the_workflow_env(scaffold: Path) -> None:
    result = run_tests(scaffold, {"GITHUB_ACTIONS": "true", "TERM": "xterm"})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "test_help_is_plain_text" in result.stdout
    assert "1 failed" in result.stdout
