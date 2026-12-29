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
# Variables that switch typer's and rich's styling on or off. A developer's own
# setting of any of them would decide the outcome instead of the workflow's env
TERMINAL_SWITCHES = (
    "GITHUB_ACTIONS",
    "FORCE_COLOR",
    "PY_COLORS",
    "_TYPER_FORCE_DISABLE_TERMINAL",
    "NO_COLOR",
    "TTY_COMPATIBLE",
    "TTY_INTERACTIVE",
    "TERM",
    "COLUMNS",
)
# What a checkout's template/ can hold that a shipped one never does: caches
# (some binary), a lock, or an environment left by a uv command run inside it
STRAYS = shutil.ignore_patterns("__pycache__", ".*_cache", ".venv", "uv.lock")


def workflow_env() -> dict[str, str]:
    """The literal variables in the template test workflow's job `env:` block."""
    text = (paths.template_root() / ".github/workflows/test.yml").read_text()
    block = re.search(r"^    env:\n((?:      .*\n)+)", text, re.MULTILINE)
    assert block is not None
    # A value ends at an inline comment; one with an expression is not literal
    pairs = re.findall(
        r"^      ([A-Za-z_]+): ([^$#\n]+?)(?: +#.*)?$", block.group(1), re.MULTILINE
    )
    return {key: value.strip().strip('"') for key, value in pairs}


def fill_template(template: Path, repo: Path) -> Path:
    """Copy ``template`` to ``repo`` without strays and fill its placeholders."""
    shutil.copytree(template, repo, ignore=STRAYS)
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


@pytest.fixture(scope="module")
def scaffold(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The shipped template with its placeholders filled in, as init.sh does."""
    return fill_template(
        paths.template_root(), tmp_path_factory.mktemp("scaffold") / NAME
    )


def scaffold_env(extra: dict[str, str]) -> dict[str, str]:
    """This process's environment without the terminal switches, plus ``extra``."""
    drop = {*TERMINAL_SWITCHES, "VIRTUAL_ENV", "UV_PYTHON"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update(extra)
    return env


def run_tests(repo: Path, extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=repo,
        env=scaffold_env(extra),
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


def test_inherited_terminal_switches_do_not_reach_the_scaffold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in TERMINAL_SWITCHES:
        monkeypatch.setenv(name, "1")
    assert scaffold_env({"TERM": "xterm"}).keys() & set(TERMINAL_SWITCHES) == {"TERM"}
    assert scaffold_env({"TERM": "xterm"})["TERM"] == "xterm"


def test_fill_skips_strays_a_checkout_can_hold(tmp_path: Path) -> None:
    template = tmp_path / "template"
    (template / "src/MODULE__NAME").mkdir(parents=True)
    (template / "src/MODULE__NAME/__init__.py").write_text('"""PROJECT__NAME."""\n')
    for stray in (
        ".ruff_cache/0.1/blob",
        "src/MODULE__NAME/__pycache__/x.pyc",
        ".venv/bin/py",
    ):
        (template / stray).parent.mkdir(parents=True, exist_ok=True)
        (template / stray).write_bytes(b"\xff\xfe\x00binary")
    (template / "uv.lock").write_text("stale\n")
    repo = fill_template(template, tmp_path / NAME)
    assert (repo / f"src/{MODULE}/__init__.py").read_text() == f'"""{NAME}."""\n'
    assert sorted(
        p.relative_to(repo).as_posix() for p in repo.rglob("*") if p.is_file()
    ) == [f"src/{MODULE}/__init__.py"]
