"""``symlink check`` and ``symlink create`` on scratch repos, through the CLI.

A scratch directory stands in for each mount, the machine is built over
tmp_path, and no test reads a real synced folder.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import (
    DRIVE,
    SYMLINK_RECORD,
    add_worktree,
    drive_mount,
    git_init,
    run_cli,
    write,
)
from typer.testing import CliRunner

from repotemplates.cli import app
from repotemplates.symlinks.machine import Machine, load_setting, save_root
from repotemplates.symlinks.record import Symlink

SHARED = Symlink(path="data/external", kind="shared-drive", folder="Data", drive=DRIVE)


@pytest.fixture
def cli_machine(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> Machine:
    monkeypatch.setattr("repotemplates.cli.current_machine", lambda: machine)
    return machine


def tree(path: Path) -> list[str]:
    return sorted(str(p.relative_to(path)) for p in path.rglob("*"))


def as_json(*argv: str) -> tuple[int, dict[str, object]]:
    code, out = run_cli(*argv, "--json")
    return code, json.loads(out)


def symlink_of(report: dict[str, object]) -> dict[str, object]:
    symlinks = report["symlinks"]
    assert isinstance(symlinks, list)
    first = symlinks[0]
    assert isinstance(first, dict)
    return first


def test_no_record_has_nothing_to_link(tmp_path: Path, cli_machine: Machine) -> None:
    repo = git_init(tmp_path / "plain")
    for command in ("check", "create"):
        code, out = run_cli("symlink", command, str(repo))
        assert code == 0 and "nothing to link: no .symlinks.toml" in out
    assert list(repo.iterdir()) == [repo / ".git"]


def test_check_names_a_missing_link_and_the_fix(symlink_repo: Path) -> None:
    code, out = run_cli("symlink", "check", str(symlink_repo))
    assert code == 1
    assert "data/external  missing  ignored" in out
    assert (
        f"make the missing symlinks with: repotemplates symlink create {symlink_repo}"
        in out
    )


def test_an_optional_link_may_be_missing(symlink_repo: Path) -> None:
    write(symlink_repo, ".symlinks.toml", SYMLINK_RECORD + "required = false\n")
    code, out = run_cli("symlink", "check", str(symlink_repo))
    assert code == 0 and "data/external (optional)" in out


def test_create_through_the_setting_then_check(
    symlink_repo: Path, cli_machine: Machine, tmp_path: Path
) -> None:
    drive = tmp_path / "drives" / DRIVE
    write(drive / "Data", "README.md", "read me\n")
    save_root(load_setting(cli_machine.setting_path), SHARED, drive)
    before = tree(drive)

    code, report = as_json("symlink", "create", str(symlink_repo))
    assert code == 0 and report["ok"] is True
    symlink = symlink_of(report)
    assert (symlink["action"], symlink["source"], symlink["state"]) == (
        "created",
        "setting",
        "ok",
    )
    assert os.readlink(symlink_repo / "data/external") == str(drive / "Data")
    assert tree(drive) == before  # nothing written inside the synced folder

    code, out = run_cli("symlink", "check", str(symlink_repo))
    assert code == 0 and "data/external  ok" in out
    # Run again: the symlink is already right
    code, report = as_json("symlink", "create", str(symlink_repo))
    assert code == 0 and symlink_of(report)["action"] == "kept"


def test_create_through_detection(symlink_repo: Path, cli_machine: Machine) -> None:
    drive = drive_mount(cli_machine)
    code, out = run_cli("symlink", "create", str(symlink_repo))
    assert code == 0, out
    assert "created" in out and f"found at {drive}" in out


def test_a_link_elsewhere_is_repointed_only_on_request(
    symlink_repo: Path, cli_machine: Machine, tmp_path: Path
) -> None:
    drive = drive_mount(cli_machine)
    old = tmp_path / "old"
    write(old, "README.md", "x")
    (symlink_repo / "data").mkdir()
    os.symlink(old, symlink_repo / "data/external")

    code, report = as_json("symlink", "create", str(symlink_repo))
    symlink = symlink_of(report)
    assert code == 0 and symlink["action"] == "kept"
    assert "pass --repoint" in str(symlink["detail"])
    assert os.readlink(symlink_repo / "data/external") == str(old)

    code, report = as_json("symlink", "create", str(symlink_repo), "--repoint")
    assert code == 0 and symlink_of(report)["action"] == "repointed"
    assert os.readlink(symlink_repo / "data/external") == str(drive / "Data")
    assert (old / "README.md").is_file()


def test_a_failed_repoint_leaves_no_temporary_symlink(
    symlink_repo: Path,
    cli_machine: Machine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drive_mount(cli_machine)
    old = tmp_path / "old"
    write(old, "README.md", "old\n")
    (symlink_repo / "data").mkdir()
    os.symlink(old, symlink_repo / "data/external")

    def refuse(src: object, dst: object) -> None:
        raise OSError("rename refused")

    monkeypatch.setattr("repotemplates.symlinks.run.os.replace", refuse)
    code, report = as_json("symlink", "create", str(symlink_repo), "--repoint")
    symlink = symlink_of(report)
    assert code == 0 and symlink["action"] == "failed"
    assert "rename refused" in str(symlink["detail"])
    assert os.readlink(symlink_repo / "data/external") == str(old)
    assert tree(symlink_repo / "data") == ["external"]


def test_a_symlinked_parent_gets_no_ignore_line(
    symlink_repo: Path, tmp_path: Path
) -> None:
    (tmp_path / "synced").mkdir()
    os.symlink(tmp_path / "synced", symlink_repo / "data")
    code, out = run_cli("symlink", "check", str(symlink_repo))
    assert code == 1 and "parent-link" in out and "data is a symlink" in out
    assert "to .gitignore" not in out


def test_a_real_directory_stops_the_link(
    symlink_repo: Path, cli_machine: Machine
) -> None:
    drive_mount(cli_machine)
    write(symlink_repo, "data/external/mine.csv", "a,b\n")
    code, report = as_json("symlink", "create", str(symlink_repo), "--repoint")
    symlink = symlink_of(report)
    assert code == 1
    assert (symlink["state"], symlink["action"]) == ("real-directory", "blocked")
    assert "never moved or deleted" in str(symlink["detail"])
    assert (symlink_repo / "data/external/mine.csv").read_text() == "a,b\n"
    assert not (symlink_repo / "data/external").is_symlink()


def test_a_path_git_does_not_ignore_stops_the_link(
    symlink_repo: Path, cli_machine: Machine
) -> None:
    drive_mount(cli_machine)
    write(symlink_repo, ".gitignore", "data/external/\n")
    code, out = run_cli("symlink", "create", str(symlink_repo))
    assert code == 1
    assert (
        "blocked" in out and "not gitignored: add /data/external to .gitignore" in out
    )
    assert not os.path.lexists(symlink_repo / "data/external")


def test_without_a_terminal_an_unfound_link_names_the_command(
    symlink_repo: Path, cli_machine: Machine
) -> None:
    code, report = as_json("symlink", "create", str(symlink_repo))
    symlink = symlink_of(report)
    assert code == 1 and symlink["action"] == "unresolved"
    detail = str(symlink["detail"])
    assert f"run repotemplates symlink create {symlink_repo} in a terminal" in detail
    assert "--target data/external=FOLDER" in detail


def test_two_matches_without_a_terminal_are_listed(
    symlink_repo: Path, cli_machine: Machine
) -> None:
    g = drive_mount(cli_machine, "x")
    h = drive_mount(cli_machine, "y")
    code, out = run_cli("symlink", "create", str(symlink_repo))
    assert code == 1 and "unresolved" in out
    assert (
        "2 folders match" in out and str(g / "Data") in out and str(h / "Data") in out
    )
    assert not os.path.lexists(symlink_repo / "data/external")


def test_a_terminal_is_asked_and_the_answer_saved(
    symlink_repo: Path,
    machine: Machine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drive_mount(machine, "x")
    h = drive_mount(machine, "y")
    tty = replace(machine, interactive=True)
    monkeypatch.setattr("repotemplates.cli.current_machine", lambda: tty)
    result = CliRunner().invoke(
        app, ["symlink", "create", str(symlink_repo), "--json"], input="2\n"
    )
    assert result.exit_code == 0, result.output
    assert os.readlink(symlink_repo / "data/external") == str(h / "Data")
    assert load_setting(machine.setting_path).root(SHARED) == str(h)


def test_target_option_links_and_saves(
    symlink_repo: Path, cli_machine: Machine, tmp_path: Path
) -> None:
    drive = tmp_path / "given" / DRIVE
    write(drive / "Data", "README.md", "x")
    code, report = as_json(
        "symlink",
        "create",
        str(symlink_repo),
        "--target",
        f"data/external={drive}/Data",
    )
    assert code == 0 and symlink_of(report)["source"] == "given"
    assert load_setting(cli_machine.setting_path).root(SHARED) == str(drive)


def test_a_target_whose_symlink_is_not_made_is_not_saved(
    symlink_repo: Path,
    cli_machine: Machine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drive = tmp_path / "given" / DRIVE
    write(drive / "Data", "README.md", "x")

    def refuse(src: object, dst: object, **kwargs: object) -> None:
        raise OSError("symlink refused")

    monkeypatch.setattr("repotemplates.symlinks.run.os.symlink", refuse)
    code, report = as_json(
        "symlink",
        "create",
        str(symlink_repo),
        "--target",
        f"data/external={drive}/Data",
    )
    assert code == 1 and symlink_of(report)["action"] == "failed"
    assert load_setting(cli_machine.setting_path).root(SHARED) is None


@pytest.mark.parametrize(
    "value",
    ["data/external", "data/external=relative", "data/external=/no/such/folder"],
)
def test_bad_target_values_exit_2(
    symlink_repo: Path, cli_machine: Machine, value: str
) -> None:
    assert run_cli("symlink", "create", str(symlink_repo), "--target", value)[0] == 2


def test_a_target_for_an_unrecorded_link_exits_2(
    symlink_repo: Path, cli_machine: Machine, tmp_path: Path
) -> None:
    code, out = run_cli(
        "symlink", "create", str(symlink_repo), "--target", f"other={tmp_path}"
    )
    assert code == 2 and "records no symlink there" in out


def test_a_record_with_a_machine_path_exits_2(
    symlink_repo: Path, cli_machine: Machine
) -> None:
    write(
        symlink_repo,
        ".symlinks.toml",
        SYMLINK_RECORD.replace(
            '"Data"', '"/mnt/x/Shared drives/Example Team Drive/Data"'
        ),
    )
    for command in ("check", "create"):
        code, out = run_cli("symlink", command, str(symlink_repo))
        assert code == 2
        assert 'symlink 1 (data/external): folder "/mnt/x/' in out
        assert "is an absolute path" in out


def test_a_bad_setting_exits_2(symlink_repo: Path, cli_machine: Machine) -> None:
    write(cli_machine.setting_path.parent, "symlinks.toml", "[nope]\n")
    code, out = run_cli("symlink", "create", str(symlink_repo))
    assert code == 2 and "nope is not one of" in out


def test_runs_from_a_subdirectory(symlink_repo: Path, cli_machine: Machine) -> None:
    drive_mount(cli_machine)
    (symlink_repo / "src").mkdir()
    assert run_cli("symlink", "create", str(symlink_repo / "src"))[0] == 0
    assert (symlink_repo / "data/external").is_symlink()


def test_a_tilde_directory_is_noted(symlink_repo: Path) -> None:
    (symlink_repo / "~" / "Example Team Drive").mkdir(parents=True)
    _, out = run_cli("symlink", "check", str(symlink_repo))
    assert "note: ~ exists: a path with a ~ that was never expanded made it" in out


def test_worktrees(symlink_repo: Path, cli_machine: Machine) -> None:
    drive = drive_mount(cli_machine)
    assert run_cli("symlink", "create", str(symlink_repo))[0] == 0
    wt = add_worktree(symlink_repo, ".symlinks.toml", ".gitignore")

    code, out = run_cli("symlink", "check", str(symlink_repo), "--worktrees", "--json")
    reports = json.loads(out)
    assert code == 1
    assert [(r["path"], r["ok"]) for r in reports] == [
        (str(symlink_repo), True),
        (str(wt), False),
    ]
    assert reports[1]["symlinks"][0]["state"] == "missing"

    # The worktree takes the main checkout's symlink, with no mount to detect
    os.rename(drive.parents[1], drive.parents[2] / "moved")
    moved = drive.parents[2] / "moved" / "Shared drives" / DRIVE / "Data"
    os.symlink(moved, symlink_repo / "data" / "new")
    os.replace(symlink_repo / "data" / "new", symlink_repo / "data/external")
    code, report = as_json("symlink", "create", str(wt))
    assert code == 0, report
    symlink = symlink_of(report)
    assert (symlink["source"], symlink["target"]) == ("checkout", str(moved))
    assert run_cli("symlink", "check", str(wt), "--worktrees")[0] == 0


def test_a_checkout_without_git_skips_the_ignore_check(
    tmp_path: Path, cli_machine: Machine
) -> None:
    drive_mount(cli_machine)
    repo = tmp_path / "nogit"
    write(repo, ".symlinks.toml", SYMLINK_RECORD)
    code, report = as_json("symlink", "create", str(repo))
    assert code == 0 and symlink_of(report)["git"] == "no git"


def test_a_git_failure_is_not_read_as_no_git(
    tmp_path: Path, cli_machine: Machine
) -> None:
    drive_mount(cli_machine)
    repo = tmp_path / "damaged"
    write(repo, ".symlinks.toml", SYMLINK_RECORD)
    write(repo, ".git", "not a gitfile\n")
    code, report = as_json("symlink", "check", str(repo))
    assert code == 1 and symlink_of(report)["git"] == "git failed"
    code, report = as_json("symlink", "create", str(repo))
    symlink = symlink_of(report)
    assert code == 1
    assert (symlink["git"], symlink["action"]) == ("git failed", "blocked")
    assert "git could not say" in str(symlink["detail"])
    assert not os.path.lexists(repo / "data/external")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any directory")
def test_a_path_that_cannot_be_read_stops_the_link(
    symlink_repo: Path, cli_machine: Machine
) -> None:
    drive_mount(cli_machine)
    locked = symlink_repo / "data"
    locked.mkdir()
    locked.chmod(0)
    try:
        code, report = as_json("symlink", "create", str(symlink_repo))
    finally:
        locked.chmod(0o755)
    symlink = symlink_of(report)
    assert code == 1
    assert (symlink["state"], symlink["action"]) == ("unreadable", "blocked")


def test_a_tracked_link_is_reported(symlink_repo: Path, tmp_path: Path) -> None:
    (symlink_repo / "data").mkdir()
    os.symlink(tmp_path, symlink_repo / "data/external")
    write(symlink_repo, ".gitignore", "")
    subprocess.run(["git", "add", "data/external"], cwd=symlink_repo, check=True)
    code, out = run_cli("symlink", "check", str(symlink_repo))
    assert code == 1 and "tracked in git" in out
    assert "git rm --cached -- data/external" in out


@pytest.mark.parametrize(
    "argv",
    [["symlink", "check", "does-not-exist"], ["symlink", "create", "does-not-exist"]],
)
def test_symlinks_usage_errors_exit_2(argv: list[str], cli_machine: Machine) -> None:
    assert run_cli(*argv)[0] == 2
