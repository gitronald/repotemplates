"""Symlinks: the user's setting, detection, symlink states, and resolution.

Every mount is a directory under tmp_path, and the machine is built over it.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import DRIVE, drive_mount, git_init, write

from repotemplates.symlinks import state
from repotemplates.symlinks.machine import (
    Machine,
    SettingError,
    current_machine,
    dropbox_roots,
    google_roots,
    load_setting,
    save_root,
)
from repotemplates.symlinks.record import Symlink, parse_record
from repotemplates.symlinks.resolve import (
    Asker,
    Resolution,
    expand,
    resolve,
    root_of,
)
from repotemplates.symlinks.state import git_state, ignore_line, inspect_symlink

SHARED = Symlink(
    path="data/external",
    kind="shared-drive",
    folder="Data",
    drive=DRIVE,
    expect=("README.md",),
)
BOX = Symlink(path="data/box", kind="dropbox", folder="Team/Data")
FOLDER = Symlink(
    path="data/shared", kind="drive-folder", folder_id="1AbCdEf", name="Example Folder"
)


def answers(*replies: str) -> tuple[Asker, list[str]]:
    """An asker that gives ``replies`` in turn, and the questions it was asked."""
    asked: list[str] = []
    queue = list(replies)

    def ask(question: str) -> str:
        asked.append(question)
        return queue.pop(0)

    return ask, asked


def run(
    symlink: Symlink,
    machine: Machine,
    *,
    others: list[Path] | None = None,
    ask: Asker | None = None,
) -> Resolution:
    return resolve(
        symlink,
        others=others or [],
        setting=load_setting(machine.setting_path),
        machine=machine,
        ask=ask,
    )


def target(res: Resolution) -> Path | None:
    return res.chosen.target if res.chosen is not None else None


# The machine and the user's setting


def test_setting_lives_under_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert current_machine().setting_path == (
        tmp_path / "xdg" / "repotemplates" / "symlinks.toml"
    )
    for unset in ("", "relative/dir"):
        monkeypatch.setenv("XDG_CONFIG_HOME", unset)
        assert current_machine().setting_path == (
            tmp_path / "home" / ".config" / "repotemplates" / "symlinks.toml"
        )


def test_no_setting_is_empty(machine: Machine) -> None:
    setting = load_setting(machine.setting_path)
    assert setting.root(SHARED) is None
    assert not machine.setting_path.exists()


def test_save_root_writes_toml_that_reads_back(machine: Machine) -> None:
    odd = replace(SHARED, drive='Team "Q" \\ Drive')
    setting = load_setting(machine.setting_path)
    save_root(setting, odd, Path("/srv/drives/team"))
    save_root(setting, BOX, Path("/srv/box"))
    save_root(setting, FOLDER, Path("/srv/folder"))
    again = load_setting(machine.setting_path)
    assert again.root(odd) == "/srv/drives/team"
    assert again.root(BOX) == "/srv/box"
    assert again.root(FOLDER) == "/srv/folder"
    text = machine.setting_path.read_text()
    assert text.startswith("# Where synced folders are on this machine")
    assert '[shared-drive]\n"Team \\"Q\\" \\\\ Drive" = "/srv/drives/team"' in text


def test_save_keeps_other_entries_and_dropbox_folders(machine: Machine) -> None:
    write(
        machine.setting_path.parent,
        "symlinks.toml",
        '[shared-drive]\n"Other Drive" = "/srv/other"\n\n'
        '[dropbox]\nroot = "/srv/box"\n\n[dropbox.folders]\n"Team/Data" = "/srv/td"\n',
    )
    setting = load_setting(machine.setting_path)
    assert setting.folder(BOX) == "/srv/td"
    save_root(setting, SHARED, Path("/srv/team"))
    again = load_setting(machine.setting_path)
    assert again.tables["shared-drive"] == {
        "Other Drive": "/srv/other",
        DRIVE: "/srv/team",
    }
    assert again.folder(BOX) == "/srv/td"


def test_a_root_that_is_not_utf8_is_refused_and_not_kept(machine: Machine) -> None:
    setting = load_setting(machine.setting_path)
    with pytest.raises(SettingError, match="cannot be written"):
        save_root(setting, SHARED, Path(os.fsdecode(b"/srv/dr\xffive")))
    assert not machine.setting_path.parent.exists()
    # The refused root is not carried into the next save
    save_root(setting, BOX, Path("/srv/box"))
    again = load_setting(machine.setting_path)
    assert again.root(BOX) == "/srv/box" and again.root(SHARED) is None


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("[onedrive]\n", "onedrive is not one of"),
        ('shared-drive = "x"\n', "shared-drive is not a table"),
        ("[shared-drive]\nx = 1\n", "shared-drive.x is not a path"),
        ('[dropbox]\nother = "x"\n', "dropbox holds root and folders only"),
        ("[shared-drive\n", "cannot be read"),
    ],
)
def test_bad_setting_is_refused(machine: Machine, text: str, needle: str) -> None:
    write(machine.setting_path.parent, "symlinks.toml", text)
    with pytest.raises(SettingError, match=needle):
        load_setting(machine.setting_path)


# Detection


def test_google_roots_under_wsl(machine: Machine) -> None:
    drive_mount(machine, "x")
    (machine.mnt_root / "c" / "Windows").mkdir(parents=True)
    (machine.mnt_root / "y" / "My Drive").mkdir(parents=True)
    (machine.mnt_root / "wsl" / "My Drive").mkdir(parents=True)  # not a drive letter
    assert google_roots(machine) == [machine.mnt_root / "x", machine.mnt_root / "y"]
    assert google_roots(replace(machine, wsl=False)) == []


def test_google_roots_on_macos(machine: Machine) -> None:
    mac = replace(machine, wsl=False, macos=True)
    cloud = mac.home / "Library" / "CloudStorage"
    (cloud / "GoogleDrive-a" / "Shared drives").mkdir(parents=True)
    (cloud / "Dropbox").mkdir()
    (mac.home / "Google Drive" / "My Drive").mkdir(parents=True)
    assert google_roots(mac) == [cloud / "GoogleDrive-a", mac.home / "Google Drive"]


def test_dropbox_roots_from_its_config(machine: Machine) -> None:
    box = machine.home / "Dropbox"
    box.mkdir()
    write(
        machine.home, ".dropbox/info.json", json.dumps({"personal": {"path": str(box)}})
    )
    # Under WSL, the Windows client's config names a Windows path
    (machine.mnt_root / "d" / "Dropbox (Team)").mkdir(parents=True)
    windows = {"business": {"path": "D:\\Dropbox (Team)"}, "x": {"path": "E:\\gone"}}
    local = "c/Users/someone/AppData/Local/Dropbox/info.json"
    write(machine.mnt_root, local, json.dumps(windows))
    write(machine.mnt_root, "c/Users/Public/AppData/Local/Dropbox/info.json", "{}")
    assert dropbox_roots(machine) == [box, machine.mnt_root / "d" / "Dropbox (Team)"]
    assert dropbox_roots(replace(machine, wsl=False)) == [box]


# Symlink states


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    return path


def symlink_to(repo: Path, target: Path | str, at: str = "data/external") -> None:
    (repo / at).parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, repo / at)


def test_states_of_a_path(repo: Path, machine: Machine) -> None:
    assert inspect_symlink(repo, SHARED).state == "missing"
    drive = drive_mount(machine)
    symlink_to(repo, drive / "Data")
    found = inspect_symlink(repo, SHARED)
    assert (found.state, found.target) == ("ok", str(drive / "Data"))


def test_real_directory_and_file_are_in_the_way(repo: Path) -> None:
    (repo / "data" / "external").mkdir(parents=True)
    assert inspect_symlink(repo, SHARED).state == "real-directory"
    write(repo, "data/box", "x")
    assert inspect_symlink(repo, BOX).state == "file"
    write(repo, "data2", "x")
    assert inspect_symlink(repo, replace(SHARED, path="data2/x")).state == "file"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any directory")
def test_a_path_that_cannot_be_read_is_a_state_not_a_crash(repo: Path) -> None:
    locked = repo / "data"
    locked.mkdir()
    locked.chmod(0)
    try:
        found = inspect_symlink(repo, SHARED)
    finally:
        locked.chmod(0o755)
    assert found.state == "unreadable" and "Permission denied" in found.detail[0]


def test_parent_link(repo: Path, tmp_path: Path) -> None:
    (tmp_path / "synced").mkdir()
    os.symlink(tmp_path / "synced", repo / "data")
    found = inspect_symlink(repo, SHARED)
    assert found.state == "parent-link" and "data is a symlink" in found.detail[0]


def test_unexpanded_tilde(repo: Path) -> None:
    symlink_to(repo, "~/Example Team Drive/Data")
    found = inspect_symlink(repo, SHARED)
    assert found.state == "tilde" and "never expanded" in found.detail[0]


def test_a_folder_named_with_a_tilde_is_not_an_unexpanded_one(
    repo: Path, tmp_path: Path, machine: Machine
) -> None:
    # Only a leading ~ is one the shell never expanded; ~archive further down
    # the path is a folder's real name
    write(tmp_path / "~archive" / "Data", "README.md", "x")
    symlink_to(repo, tmp_path / "~archive" / "Data")
    assert inspect_symlink(repo, SHARED).state == "ok"
    assert expand(str(tmp_path / "~archive"), machine) == tmp_path / "~archive"
    assert expand("~someone/drive", machine) is None


def test_empty_and_expect_failed_and_not_a_directory(
    repo: Path, tmp_path: Path
) -> None:
    (tmp_path / "empty").mkdir()
    symlink_to(repo, tmp_path / "empty")
    assert inspect_symlink(repo, SHARED).state == "empty"
    write(tmp_path / "other", "notes.txt", "x")
    symlink_to(repo, tmp_path / "other", at="data/b")
    found = inspect_symlink(repo, replace(SHARED, path="data/b"))
    assert (found.state, found.detail) == ("expect-failed", ("lacks README.md",))
    symlink_to(repo, tmp_path / "other" / "notes.txt", at="data/c")
    assert inspect_symlink(repo, replace(SHARED, path="data/c")).state == (
        "not-a-directory"
    )


def test_dropped_mount_is_not_a_wrong_path(repo: Path, machine: Machine) -> None:
    drive = drive_mount(machine)
    # The drive answers, and the folder under it is gone: a wrong path
    symlink_to(repo, drive / "Renamed")
    found = inspect_symlink(repo, SHARED)
    assert found.state == "target-missing"
    assert str(drive) in found.detail[0]
    # The mount is there but holds neither Shared drives nor My Drive: down
    (machine.mnt_root / "y").mkdir()
    symlink_to(repo, machine.mnt_root / "y" / "Shared drives" / DRIVE / "Data", "d2")
    found = inspect_symlink(repo, replace(SHARED, path="d2"))
    assert found.state == "mount-down" and "not mounted" in found.detail[0]
    # The mount's directory is gone altogether
    symlink_to(repo, machine.mnt_root / "q" / "Shared drives" / DRIVE / "Data", "d3")
    assert inspect_symlink(repo, replace(SHARED, path="d3")).state == "mount-down"


def test_a_symlink_loop_is_not_a_dropped_mount(repo: Path) -> None:
    symlink_to(repo, "external")
    found = inspect_symlink(repo, SHARED)
    assert found.state == "target-missing" and "loops" in found.detail[0]


def test_empty_mount_point_outside_drive_is_down(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(state, "MOUNT_DIRS", (tmp_path,))
    (tmp_path / "box-mount").mkdir()
    symlink_to(repo, tmp_path / "box-mount" / "Team" / "Data")
    found = inspect_symlink(repo, SHARED)
    assert found.state == "mount-down" and "is empty" in found.detail[0]
    write(tmp_path / "box-mount", "Other/x", "x")
    assert inspect_symlink(repo, SHARED).state == "target-missing"


def test_empty_user_mount_point_is_down(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(state, "USER_MOUNT_DIRS", (tmp_path,))
    (tmp_path / "someone" / "disk").mkdir(parents=True)
    symlink_to(repo, tmp_path / "someone" / "disk" / "Team" / "Data")
    assert inspect_symlink(repo, SHARED).state == "mount-down"


def test_empty_directory_that_is_no_mount_point_is_a_wrong_path(
    repo: Path, tmp_path: Path
) -> None:
    # An ordinary empty folder above a missing target is a wrong path, and not
    # what a dropped mount leaves: no mount belongs there
    (tmp_path / "projects" / "old").mkdir(parents=True)
    symlink_to(repo, tmp_path / "projects" / "old" / "Team" / "Data")
    found = inspect_symlink(repo, SHARED)
    assert found.state == "target-missing"
    assert "is empty" in found.detail[0]


def test_git_state(repo: Path) -> None:
    assert git_state(repo, SHARED, in_git=False) == "no git"
    # git sees a symlink as a file, so a pattern with a trailing slash misses it
    git_init(repo, ignore="data/external/\n")
    assert git_state(repo, SHARED, in_git=True) == "not ignored"
    write(repo, ".gitignore", "/data/external\n")
    assert git_state(repo, SHARED, in_git=True) == "ignored"
    symlink_to(repo, "/nowhere")
    assert git_state(repo, SHARED, in_git=True) == "ignored"
    write(repo, ".gitignore", "")
    subprocess.run(["git", "add", "data/external"], cwd=repo, check=True)
    assert git_state(repo, SHARED, in_git=True) == "tracked"


@pytest.mark.parametrize("path", ["d/x[1]", "d/a*b", "d/a?b", "d/a\\b", "d/a b "])
def test_ignore_line_matches_a_path_a_pattern_reads_specially(
    repo: Path, path: str
) -> None:
    symlink = replace(SHARED, path=path)
    git_init(repo, ignore=ignore_line(symlink) + "\n")
    assert git_state(repo, symlink, in_git=True) == "ignored"
    # The line names that path and no other the pattern would have matched
    assert git_state(repo, replace(SHARED, path="d/x1"), in_git=True) == "not ignored"


def test_a_glob_in_the_path_does_not_read_another_file_as_tracked(
    repo: Path,
) -> None:
    symlink = replace(SHARED, path="d/a*b")
    write(repo, "d/a1b", "x")
    git_init(repo, ignore=ignore_line(symlink) + "\n", track=("d/a1b",))
    assert git_state(repo, symlink, in_git=True) == "ignored"


# Resolution


def test_root_of() -> None:
    assert root_of(Path("/m/Shared drives/D/Data"), SHARED) == Path(
        "/m/Shared drives/D"
    )
    assert root_of(Path("/m/elsewhere"), SHARED) is None
    assert root_of(Path("/m/x"), FOLDER) == Path("/m/x")


def test_detects_a_shared_drive(machine: Machine) -> None:
    drive = drive_mount(machine)
    res = run(SHARED, machine)
    assert res.chosen is not None
    assert (res.chosen.target, res.chosen.source) == (drive / "Data", "detected")


def test_another_checkout_comes_first(machine: Machine, tmp_path: Path) -> None:
    drive_mount(machine)
    elsewhere = tmp_path / "copy" / "Data"
    elsewhere.mkdir(parents=True)
    main = tmp_path / "main"
    symlink_to(main, elsewhere)
    res = run(SHARED, machine, others=[main])
    assert res.chosen is not None and res.chosen.source == "checkout"
    assert res.chosen.target == elsewhere


def test_a_checkout_link_through_its_own_symlink_is_followed(
    machine: Machine, tmp_path: Path
) -> None:
    drive = drive_mount(machine)
    (drive / "Data" / "covers").mkdir()
    main = git_init(tmp_path / "main")
    os.symlink(drive / "Data", main / "store")
    (main / "data").mkdir()
    os.symlink("../store/covers", main / "data" / "external")
    res = run(replace(SHARED, folder="Data/covers"), machine, others=[main])
    # The folder itself, not a path that runs through the other checkout
    assert target(res) == drive / "Data" / "covers"
    assert res.chosen is not None and res.chosen.root == drive


def test_a_checkout_link_to_its_own_directory_is_passed_over(
    machine: Machine, tmp_path: Path
) -> None:
    main = git_init(tmp_path / "main")
    (main / "local" / "Data").mkdir(parents=True)
    (main / "data").mkdir()
    os.symlink("../local/Data", main / "data" / "external")
    res = run(SHARED, machine, others=[main])
    assert res.chosen is None and "points inside that checkout" in res.notes[0]


def test_another_checkout_comes_before_the_setting(
    machine: Machine, tmp_path: Path
) -> None:
    mine = tmp_path / "mine"
    write(mine / "Data", "README.md", "x")
    save_root(load_setting(machine.setting_path), SHARED, mine)
    elsewhere = tmp_path / "copy" / "Data"
    elsewhere.mkdir(parents=True)
    main = tmp_path / "main"
    symlink_to(main, elsewhere)
    res = run(SHARED, machine, others=[main])
    assert res.chosen is not None and res.chosen.source == "checkout"
    assert res.chosen.target == elsewhere
    # With no other checkout, the setting gives its own folder
    assert target(run(SHARED, machine)) == mine / "Data"


def test_a_broken_checkout_link_is_passed_over(
    machine: Machine, tmp_path: Path
) -> None:
    drive = drive_mount(machine)
    main = tmp_path / "main"
    symlink_to(main, tmp_path / "gone")
    res = run(SHARED, machine, others=[main])
    assert target(res) == drive / "Data"
    assert any("does not exist" in n for n in res.notes)


def test_setting_comes_before_detection(machine: Machine, tmp_path: Path) -> None:
    drive_mount(machine)
    mine = tmp_path / "mine"
    write(mine / "Data", "README.md", "x")
    save_root(load_setting(machine.setting_path), SHARED, mine)
    res = run(SHARED, machine)
    assert res.chosen is not None and res.chosen.source == "setting"
    assert res.chosen.target == mine / "Data"


def test_a_setting_that_is_missing_falls_through(
    machine: Machine, tmp_path: Path
) -> None:
    drive = drive_mount(machine)
    save_root(load_setting(machine.setting_path), SHARED, tmp_path / "gone")
    res = run(SHARED, machine)
    assert target(res) == drive / "Data"
    assert any("does not exist" in n for n in res.notes)


def test_setting_expands_a_leading_tilde(machine: Machine) -> None:
    write(machine.home / "drive" / "Data", "README.md", "x")
    write(
        machine.setting_path.parent,
        "symlinks.toml",
        f'[shared-drive]\n"{DRIVE}" = "~/drive"\n',
    )
    assert target(run(SHARED, machine)) == machine.home / "drive" / "Data"


def test_dropbox_per_folder_setting(machine: Machine, tmp_path: Path) -> None:
    (tmp_path / "td").mkdir()
    write(
        machine.setting_path.parent,
        "symlinks.toml",
        f'[dropbox]\nroot = "{tmp_path}/nope"\n\n'
        f'[dropbox.folders]\n"Team/Data" = "{tmp_path}/td"\n',
    )
    assert target(run(BOX, machine)) == tmp_path / "td"


def test_two_matches_are_never_guessed(machine: Machine) -> None:
    drive_mount(machine, "x")
    drive_mount(machine, "y")
    res = run(SHARED, machine)
    assert res.chosen is None
    assert [m.target.parts[-4] for m in res.matches] == ["x", "y"]


def test_two_matches_are_asked_about_and_saved(machine: Machine) -> None:
    drive_mount(machine, "x")
    second = drive_mount(machine, "y")
    ask, asked = answers("2")
    res = run(SHARED, machine, ask=ask)
    assert target(res) == second / "Data"
    assert "2 folders match" in asked[0] and "1. " in asked[0]
    # Saved, so the next run resolves through the setting and asks nothing
    assert load_setting(machine.setting_path).root(SHARED) == str(second)
    again = run(SHARED, machine)
    assert again.chosen is not None and again.chosen.source == "setting"


def test_asks_when_nothing_is_found_and_saves(machine: Machine, tmp_path: Path) -> None:
    mine = tmp_path / "elsewhere" / DRIVE
    write(mine / "Data", "README.md", "x")
    ask, asked = answers("relative/path", str(tmp_path / "nope"), str(mine))
    res = run(SHARED, machine, ask=ask)
    assert res.chosen is not None and res.chosen.source == "asked"
    assert res.chosen.target == mine / "Data"
    assert "is not an absolute path" in asked[1]
    assert "is not a folder" in asked[2]
    assert load_setting(machine.setting_path).root(SHARED) == str(mine)


def test_an_answer_may_name_the_target_itself(machine: Machine, tmp_path: Path) -> None:
    mine = tmp_path / "x" / DRIVE
    write(mine / "Data", "README.md", "x")
    ask, _ = answers(str(mine / "Data"))
    assert target(run(SHARED, machine, ask=ask)) == mine / "Data"
    assert load_setting(machine.setting_path).root(SHARED) == str(mine)


def test_an_empty_answer_skips(machine: Machine) -> None:
    ask, _ = answers("")
    res = run(SHARED, machine, ask=ask)
    assert res.chosen is None and res.skipped
    assert not machine.setting_path.exists()


def test_three_bad_answers_are_reported(machine: Machine) -> None:
    ask, asked = answers("a", "b", "c")
    res = run(SHARED, machine, ask=ask)
    assert res.chosen is None and not res.skipped and len(asked) == 3
    assert any("no usable answer after 3 tries: c is not" in n for n in res.notes)


def test_a_digit_int_refuses_is_an_answer_not_a_crash(machine: Machine) -> None:
    drive_mount(machine, "x")
    drive_mount(machine, "y")
    # A superscript two is a digit to str.isdigit and not to int
    ask, asked = answers("\u00b2", "")
    res = run(SHARED, machine, ask=ask)
    assert res.chosen is None and res.skipped and len(asked) == 2
    assert "is not an absolute path" in asked[1]


def test_without_a_terminal_nothing_is_asked(machine: Machine) -> None:
    res = run(SHARED, machine)
    assert res.chosen is None and not res.skipped and not res.matches


def test_a_drive_folder_in_its_owners_drive_is_asked_for(machine: Machine) -> None:
    (machine.mnt_root / "x" / "My Drive" / "Example Folder").mkdir(parents=True)
    assert run(FOLDER, machine).chosen is None
    ask, asked = answers(str(machine.mnt_root / "x" / "My Drive" / "Example Folder"))
    res = run(FOLDER, machine, ask=ask)
    assert res.chosen is not None and 'Drive folder "Example Folder"' in asked[0]
    assert load_setting(machine.setting_path).root(FOLDER) == str(res.chosen.target)


def shortcut_target(machine: Machine, letter: str, *below: str) -> Path:
    """A shared folder as a Drive mount shows it to someone it was shared with."""
    mount = machine.mnt_root / letter
    (mount / "My Drive").mkdir(parents=True)
    folder = mount / ".shortcut-targets-by-id" / "1AbCdEf" / "Example Folder"
    folder.joinpath(*below).mkdir(parents=True)
    return folder


def test_a_shared_drive_folder_is_detected_by_its_id(machine: Machine) -> None:
    folder = shortcut_target(machine, "x")
    res = run(FOLDER, machine)
    assert target(res) == folder
    assert res.chosen is not None and res.chosen.source == "detected"
    assert res.chosen.root == folder


def test_a_shared_drive_folder_with_a_path_below_it(machine: Machine) -> None:
    folder = shortcut_target(machine, "x", "Data", "raw")
    assert target(run(replace(FOLDER, folder="Data/raw"), machine)) == (
        folder / "Data" / "raw"
    )
    res = run(replace(FOLDER, folder="Other"), machine)
    assert res.chosen is None and "holds no Other" in res.notes[0]


def test_another_id_or_name_is_not_this_drive_folder(machine: Machine) -> None:
    shortcut_target(machine, "x")
    assert run(replace(FOLDER, folder_id="2Other"), machine).chosen is None
    assert run(replace(FOLDER, name="Renamed"), machine).chosen is None


@pytest.mark.parametrize("name", ["../../My Drive/Private", "..", "a/b", "a\\b"])
def test_a_name_that_is_not_one_folder_is_never_joined_into_a_path(
    machine: Machine, name: str
) -> None:
    shortcut_target(machine, "x")
    (machine.mnt_root / "x" / "My Drive" / "Private").mkdir(parents=True)
    (machine.mnt_root / "x" / ".shortcut-targets-by-id" / "1AbCdEf" / "a" / "b").mkdir(
        parents=True
    )
    assert run(replace(FOLDER, name=name), machine).chosen is None


def test_a_drive_folder_on_two_accounts_is_never_guessed(machine: Machine) -> None:
    first = shortcut_target(machine, "x")
    second = shortcut_target(machine, "y")
    res = run(FOLDER, machine)
    assert res.chosen is None
    assert [c.target for c in res.matches] == [first, second]


def test_dropbox_detected_from_its_config(machine: Machine) -> None:
    box = machine.home / "Dropbox"
    (box / "Team" / "Data").mkdir(parents=True)
    write(
        machine.home, ".dropbox/info.json", json.dumps({"personal": {"path": str(box)}})
    )
    assert target(run(BOX, machine)) == box / "Team" / "Data"


def test_the_record_parses_into_what_resolve_takes() -> None:
    (symlink,) = parse_record(
        f'[[symlink]]\npath = "data/external"\nkind = "shared-drive"\n'
        f'drive = "{DRIVE}"\nfolder = "Data"\nexpect = ["README.md"]\n'
    )
    assert symlink == SHARED
