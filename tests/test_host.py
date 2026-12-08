"""The packaged skills: their layout, the commands they name, and installs."""

from __future__ import annotations

from pathlib import Path

import pytest
from pkgskills.testing import (
    assert_prompt_commands,
    assert_spec_conformant,
    sandbox,
)
from typer.testing import CliRunner

from repotemplates.cli import app
from repotemplates.host import HOST

SKILLS = (
    "install-template",
    "install-renovatabot",
    "check-publishing",
    "setup-symlinks",
)


def test_spec_conformant() -> None:
    assert_spec_conformant(HOST)


def test_prompt_commands_exist() -> None:
    # Every `{cli} <command>` a body names is a command the CLI has
    assert_prompt_commands(HOST, app)


@pytest.mark.parametrize("name", SKILLS)
def test_skill_prints_body(name: str) -> None:
    result = CliRunner().invoke(app, ["skill", name])
    assert result.exit_code == 0
    assert result.output.startswith("# ")
    assert "{cli}" not in result.output


def test_bodies_name_no_checkout_paths() -> None:
    # A printed body has no checkout around it, so `scripts/...` resolves nowhere
    for name in SKILLS:
        out = CliRunner().invoke(app, ["skill", name]).output
        assert "`scripts/" not in out
        assert "docs/guides/" not in out or "github.com" in out


def test_global_install_writes_stubs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = sandbox(tmp_path, monkeypatch)
    runner = CliRunner()
    assert runner.invoke(app, ["install"]).exit_code == 0
    for name in SKILLS:
        stub = box.home / ".claude/skills" / name / "SKILL.md"
        text = stub.read_text()
        assert f"repotemplates skill {name}" in text
        assert 'pkgskills-mode: "global"' in text
        assert (box.home / ".agents/skills" / name / "SKILL.md").is_file()
    assert runner.invoke(app, ["install", "--check"]).exit_code == 0


def test_local_install_uses_uv_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = sandbox(tmp_path, monkeypatch)
    assert CliRunner().invoke(app, ["install", "--local"]).exit_code == 0
    stub = box.repo / ".claude/skills/install-template/SKILL.md"
    assert "uv run repotemplates skill install-template" in stub.read_text()
    # setup-symlinks acts on the repo it is run in, so --local is its route
    symlinks = (box.repo / ".claude/skills/setup-symlinks/SKILL.md").read_text()
    assert "uv run repotemplates skill setup-symlinks" in symlinks
    assert 'pkgskills-mode: "local"' in symlinks


def test_a_repo_carries_setup_symlinks_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = sandbox(tmp_path, monkeypatch)
    runner = CliRunner()
    named = ["install", "setup-symlinks", "--local"]
    assert runner.invoke(app, named).exit_code == 0
    stubs = sorted(p.parent.name for p in box.repo.glob(".claude/skills/*/SKILL.md"))
    assert stubs == ["setup-symlinks"]
    stub = (box.repo / ".claude/skills/setup-symlinks/SKILL.md").read_text()
    # The stub checks and repairs itself by name, so it never writes the others
    checks = [line for line in stub.splitlines() if "--check" in line]
    assert checks and all("setup-symlinks" in line for line in checks)
    assert runner.invoke(app, [*named, "--check"]).exit_code == 0
    # A global install on the same machine leaves the carried stub in place
    assert runner.invoke(app, ["install"]).exit_code == 0
    assert (box.repo / ".claude/skills/setup-symlinks/SKILL.md").read_text() == stub
