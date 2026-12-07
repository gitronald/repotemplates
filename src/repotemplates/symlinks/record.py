"""The record: ``.symlinks.toml`` at the repo root, what the repo links to.

Each ``[[symlink]]`` names a folder the way its drive names it, never by a path
on one machine, so the same record serves every checkout and every machine.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

__all__ = [
    "KINDS",
    "RECORD",
    "RecordError",
    "Symlink",
    "load_record",
    "machine_path",
    "parse_record",
]

RECORD = ".symlinks.toml"
KINDS = ("shared-drive", "drive-folder", "dropbox")

# Every kind takes these; ``path`` and ``kind`` are required
COMMON = ("path", "kind", "folder", "required", "expect")
# What each kind records beyond them, all required. A dropbox symlink records only
# the path below the Dropbox folder, so its ``folder`` is required too.
KIND_KEYS: dict[str, tuple[str, ...]] = {
    "shared-drive": ("drive",),
    "drive-folder": ("id", "name"),
    "dropbox": (),
}

_ROOTS = {
    "shared-drive": "the drive's root",
    "drive-folder": "the shared folder",
    "dropbox": "the Dropbox folder",
}
_DRIVE_LETTER = re.compile(r"^[A-Za-z]:")
_HOME_VARS = ("$home", "${home}", "%userprofile%", "%homepath%", "%homedrive%")


class RecordError(Exception):
    """The record cannot be used: every problem found, one per line."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Symlink:
    """One recorded symlink.

    ``path`` is where the symlink goes, relative to the repo root. ``folder`` is
    the path below the synced root (the shared drive, the Drive folder, or the
    Dropbox folder), empty for the root itself. ``drive`` names a shared drive;
    ``folder_id`` and ``name`` are a Drive folder's id and name (``id`` in the
    record). ``expect`` lists paths that must exist through the symlink.
    """

    path: str
    kind: str
    folder: str = ""
    drive: str | None = None
    folder_id: str | None = None
    name: str | None = None
    required: bool = True
    expect: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        """The symlink's root in the user's setting: drive name, folder id, or root."""
        if self.kind == "shared-drive" and self.drive is not None:
            return self.drive
        if self.kind == "drive-folder" and self.folder_id is not None:
            return self.folder_id
        return "root"

    @property
    def label(self) -> str:
        """The synced root, as a person names it."""
        if self.kind == "shared-drive":
            return f'shared drive "{self.drive}"'
        if self.kind == "drive-folder":
            return f'Drive folder "{self.name}" (id {self.folder_id})'
        return "the Dropbox folder"

    def to_dict(self) -> dict[str, object]:
        out: dict[str, object] = {"path": self.path, "kind": self.kind}
        if self.drive is not None:
            out["drive"] = self.drive
        if self.folder_id is not None:
            out["id"] = self.folder_id
        if self.name is not None:
            out["name"] = self.name
        out |= {
            "folder": self.folder,
            "required": self.required,
            "expect": list(self.expect),
        }
        return out


def machine_path(value: str) -> str | None:
    """What makes ``value`` a place on one machine, or None.

    A home directory (``~``, ``$HOME``, ``%USERPROFILE%``), a drive letter
    (``X:``), or an absolute path (``/``, ``\\``, a UNC share).
    """
    lowered = value.lower()
    if value.startswith("~") or any(var in lowered for var in _HOME_VARS):
        return "a home-directory path"
    if _DRIVE_LETTER.match(value):
        return "a drive letter"
    if value.startswith(("/", "\\")):
        return "an absolute path"
    return None


def _relative(value: str, *, empty_ok: bool) -> tuple[str | None, str | None]:
    """The path normalized, or why it is not a relative path below a root."""
    if (why := machine_path(value)) is not None:
        return None, f"is {why}"
    if "\\" in value:
        return None, "uses \\; separate path parts with /"
    parts = PurePosixPath(value).parts
    if ".." in parts:
        return None, "climbs out with .."
    if not parts:
        return ("", None) if empty_ok else (None, "is empty")
    return str(PurePosixPath(*parts)), None


def _name(value: str, *, single: bool) -> str | None:
    """Why ``value`` cannot be a drive's or a folder's name, or None."""
    if not value.strip():
        return "is empty"
    if (why := machine_path(value)) is not None:
        return f"is {why}"
    if single and ("/" in value or "\\" in value or value in (".", "..")):
        return "is not a single name"
    return None


def _show(value: object) -> str:
    return f'"{value}"' if isinstance(value, str) else repr(value)


def _hint(field: str, kind: str) -> str:
    if field == "path":
        return "record where the symlink goes, relative to the repo root"
    if field == "folder":
        return f"record the path below {_ROOTS[kind]}"
    if field == "expect":
        return "record a path below the symlink"
    if field == "id":
        return "record the folder's Drive id"
    return "record the name the drive shows, not where it is mounted"


def _parse_symlink(
    i: int, raw: dict[str, object], problems: list[str]
) -> Symlink | None:
    where = f"symlink {i}"
    if isinstance(path := raw.get("path"), str) and path:
        where = f"symlink {i} ({path})"

    def bad(field: str, why: str) -> None:
        problems.append(f"{RECORD}: {where}: {field} {why}")

    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        bad("kind", f"is {_show(kind)}; use one of {', '.join(KINDS)}")
        return None
    allowed = (*COMMON, *KIND_KEYS[kind])
    for key in raw:
        if key not in allowed:
            bad(key, f"is not a {kind} field; it takes {', '.join(allowed)}")
    needed = ("path", *KIND_KEYS[kind], *(("folder",) if kind == "dropbox" else ()))
    for key in needed:
        if key not in raw:
            bad(key, f"is missing; a {kind} symlink records it")
    before = len(problems)

    fields: dict[str, str] = {}
    for key in ("path", "folder", "drive", "id", "name"):
        if key not in raw:
            continue
        value = raw[key]
        if not isinstance(value, str):
            bad(key, f"is {_show(value)}, not a string")
            continue
        if key in ("path", "folder"):
            norm, why = _relative(value, empty_ok=key == "folder" and kind != "dropbox")
        else:
            norm, why = value, _name(value, single=key in ("drive", "id"))
        if why is not None:
            bad(key, f"{_show(value)} {why}; {_hint(key, kind)}")
        elif norm is not None:
            fields[key] = norm
    if (path := fields.get("path")) is not None and path.split("/")[
        0
    ].lower() == ".git":
        bad("path", f"{_show(path)} is inside .git")

    required = raw.get("required", True)
    if not isinstance(required, bool):
        bad("required", f"is {_show(required)}, not true or false")
    expect: list[str] = []
    raw_expect = raw.get("expect", [])
    items: list[object] = []
    if isinstance(raw_expect, list):
        items = list(raw_expect)
    else:
        bad("expect", f"is {_show(raw_expect)}, not a list of paths")
    for j, item in enumerate(items):
        if not isinstance(item, str):
            bad(f"expect[{j}]", f"is {_show(item)}, not a string")
            continue
        norm, why = _relative(item, empty_ok=False)
        if why is not None:
            bad(f"expect[{j}]", f"{_show(item)} {why}; {_hint('expect', kind)}")
        elif norm is not None:
            expect.append(norm)

    if len(problems) > before or "path" not in fields:
        return None
    return Symlink(
        path=fields["path"],
        kind=kind,
        folder=fields.get("folder", ""),
        drive=fields.get("drive"),
        folder_id=fields.get("id"),
        name=fields.get("name"),
        required=bool(required),
        expect=tuple(expect),
    )


def _overlaps(symlinks: list[Symlink]) -> list[str]:
    """Two symlinks at one path, or one inside another, which would write through
    the outer symlink into the synced folder."""
    problems: list[str] = []
    for i, a in enumerate(symlinks):
        for b in symlinks[i + 1 :]:
            if a.path == b.path:
                problems.append(f"{RECORD}: two symlinks go at {a.path}")
            elif b.path.startswith(a.path + "/") or a.path.startswith(b.path + "/"):
                problems.append(
                    f"{RECORD}: {a.path} and {b.path} nest; one symlink would be "
                    "made inside the other's synced folder"
                )
    return problems


def parse_record(text: str) -> list[Symlink]:
    """The symlinks in a record's text. Raises :class:`RecordError`."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RecordError([f"{RECORD}: not valid TOML: {exc}"]) from exc
    problems = [
        f"{RECORD}: {key} is not part of the record; it holds [[symlink]] tables only"
        for key in data
        if key != "symlink"
    ]
    raw_symlinks = data.get("symlink", [])
    tables: list[dict[str, object]] = []
    if isinstance(raw_symlinks, list) and all(
        isinstance(t, dict) for t in raw_symlinks
    ):
        tables = list(raw_symlinks)
    else:
        problems.append(f"{RECORD}: symlink is not a list of tables; write [[symlink]]")
    symlinks = [
        symlink
        for i, raw in enumerate(tables, start=1)
        if (symlink := _parse_symlink(i, raw, problems)) is not None
    ]
    problems += _overlaps(symlinks)
    if problems:
        raise RecordError(problems)
    return symlinks


def load_record(root: Path) -> list[Symlink] | None:
    """The repo's symlinks, or None when it has no record. Raises RecordError."""
    path = root / RECORD
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise RecordError([f"{RECORD}: cannot be read: {exc}"]) from exc
    return parse_record(text)
