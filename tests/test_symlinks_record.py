"""The symlinks record: parsing, validation, and the refusal of machine paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from repotemplates.symlinks.record import (
    RECORD,
    RecordError,
    Symlink,
    load_record,
    machine_path,
    parse_record,
)

SHARED = """
[[symlink]]
path = "data/external"
kind = "shared-drive"
drive = "Example Team Drive"
folder = "Data"
expect = ["README.md"]
"""


def problems(text: str) -> list[str]:
    with pytest.raises(RecordError) as caught:
        parse_record(text)
    return caught.value.problems


def test_shared_drive_link() -> None:
    assert parse_record(SHARED) == [
        Symlink(
            path="data/external",
            kind="shared-drive",
            folder="Data",
            drive="Example Team Drive",
            expect=("README.md",),
        )
    ]


def test_each_kind_and_defaults() -> None:
    symlinks = parse_record(
        """
[[symlink]]
path = "data/shared/"
kind = "drive-folder"
id = "1AbCdEf"
name = "Example Folder"

[[symlink]]
path = "./data/box"
kind = "dropbox"
folder = "Team/Data"
required = false
"""
    )
    assert [(lnk.path, lnk.kind, lnk.key, lnk.folder) for lnk in symlinks] == [
        ("data/shared", "drive-folder", "1AbCdEf", ""),
        ("data/box", "dropbox", "root", "Team/Data"),
    ]
    assert symlinks[0].required and not symlinks[1].required
    assert symlinks[0].to_dict()["id"] == "1AbCdEf"


def test_no_record_is_none(tmp_path: Path) -> None:
    assert load_record(tmp_path) is None
    (tmp_path / RECORD).write_text(SHARED)
    record = load_record(tmp_path)
    assert record is not None and record[0].drive == "Example Team Drive"


def test_an_empty_record_has_no_links() -> None:
    assert parse_record("") == []


@pytest.mark.parametrize(
    ("value", "why"),
    [
        ("~/Data", "a home-directory path"),
        ("~", "a home-directory path"),
        ("$HOME/Data", "a home-directory path"),
        ("%USERPROFILE%\\Data", "a home-directory path"),
        ("X:\\Shared drives\\Data", "a drive letter"),
        ("x:/Data", "a drive letter"),
        ("/mnt/x/Shared drives/Data", "an absolute path"),
        ("\\\\server\\share", "an absolute path"),
        ("Data/Raw", None),
    ],
)
def test_machine_path(value: str, why: str | None) -> None:
    assert machine_path(value) == why


@pytest.mark.parametrize(
    ("field", "value", "why"),
    [
        ("folder", "/mnt/x/Shared drives/Example Team Drive/Data", "an absolute path"),
        ("folder", "X:/Shared drives/Example Team Drive", "a drive letter"),
        ("folder", "~/Example Team Drive/Data", "a home-directory path"),
        ("path", "/home/someone/repo/data", "an absolute path"),
        ("drive", "X:", "a drive letter"),
        ("drive", "~/Example Team Drive", "a home-directory path"),
    ],
)
def test_refuses_machine_paths_naming_the_field(
    field: str, value: str, why: str
) -> None:
    text = SHARED.replace(f'{field} = "', f'{field} = "{value}" #', 1)
    (problem,) = problems(text)
    assert problem.startswith(f"{RECORD}: symlink 1")
    assert f'{field} "{value}" is {why}' in problem


def test_refuses_a_machine_path_in_expect() -> None:
    text = SHARED.replace('["README.md"]', '["README.md", "/abs/file"]')
    (problem,) = problems(text)
    assert 'expect[1] "/abs/file" is an absolute path' in problem


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        (SHARED.replace("shared-drive", "onedrive"), 'kind is "onedrive"'),
        (SHARED.replace('drive = "Example Team Drive"\n', ""), "drive is missing"),
        (SHARED.replace("folder =", "folders ="), "folders is not a shared-drive"),
        (SHARED.replace('"data/external"', '"../data"'), "climbs out with .."),
        (SHARED.replace('"data/external"', '"data\\\\ext"'), "uses \\"),
        (SHARED.replace('"data/external"', '".git/x"'), "inside .git"),
        # The same directory where the filesystem ignores case
        (SHARED.replace('"data/external"', '".GIT/x"'), "inside .git"),
        (SHARED.replace('"data/external"', '""'), 'path "" is empty'),
        (SHARED.replace('"Example Team Drive"', '"a/b"'), "not a single name"),
        (SHARED.replace("expect = [", "required = 1\nexpect = ["), "not true or"),
        (SHARED.replace('["README.md"]', '"README.md"'), "not a list of paths"),
        (SHARED.replace("[[symlink]]", "[symlink]"), "write [[symlink]]"),
        (SHARED + "\n[extra]\nx = 1\n", "extra is not part of the record"),
        ("[[symlink]\n", "not valid TOML"),
        (
            '[[symlink]]\npath = "d"\nkind = "dropbox"\n',
            "folder is missing; a dropbox symlink records it",
        ),
        (
            '[[symlink]]\npath = "d"\nkind = "drive-folder"\nname = "Example Folder"\n',
            "id is missing",
        ),
    ],
)
def test_refusals(text: str, needle: str) -> None:
    assert any(needle in p for p in problems(text)), problems(text)


def test_reports_every_problem_at_once() -> None:
    text = SHARED.replace('"Data"', '"/abs"') + SHARED.replace(
        "data/external", "~/data"
    )
    found = problems(text)
    assert len(found) == 2
    assert "symlink 1 (data/external): folder" in found[0]
    assert "symlink 2 (~/data): path" in found[1]


@pytest.mark.parametrize(
    ("second", "needle"),
    [("data/external", "two symlinks go at"), ("data/external/raw", "nest")],
)
def test_refuses_overlapping_links(second: str, needle: str) -> None:
    text = SHARED + SHARED.replace('"data/external"', f'"{second}"')
    (problem,) = problems(text)
    assert needle in problem
