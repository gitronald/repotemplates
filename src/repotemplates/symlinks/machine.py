"""What resolution reads from the machine: the user's setting and the sync
clients' usual folders.

Every fact about the machine is a field of :class:`Machine`, so tests build one
over ``tmp_path`` and nothing reads a real home directory or a real mount.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from repotemplates.symlinks.record import KINDS, Symlink

__all__ = [
    "DRIVE_MARKERS",
    "Machine",
    "Setting",
    "SettingError",
    "current_machine",
    "dropbox_roots",
    "google_roots",
    "is_dir",
    "load_setting",
    "save_root",
]

# A Google Drive for desktop mount holds one or both at its root
DRIVE_MARKERS = ("Shared drives", "My Drive")
_WINDOWS_PATH = re.compile(r"^([A-Za-z]):[\\/](.*)$")
_NOT_USERS = {"All Users", "Default", "Default User", "Public"}
_HEADER = """\
# Where synced folders are on this machine, for `repotemplates symlink`.
# The command rewrites this file when it saves an answer, so comments go.
"""


@dataclass(frozen=True)
class Machine:
    """The machine resolution runs on.

    ``mnt_root`` is where WSL mounts Windows drives. ``interactive`` is whether
    there is a terminal to ask on.
    """

    home: Path
    config_home: Path
    mnt_root: Path = Path("/mnt")
    wsl: bool = False
    macos: bool = False
    interactive: bool = False

    @property
    def setting_path(self) -> Path:
        return self.config_home / "repotemplates" / "symlinks.toml"


def _is_wsl() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        release = Path("/proc/sys/kernel/osrelease").read_text().lower()
    except OSError:
        return False
    return "microsoft" in release or "wsl" in release


def current_machine() -> Machine:
    """This machine, from ``HOME``, ``XDG_CONFIG_HOME``, and the terminal.

    The setting lives under ``$XDG_CONFIG_HOME``, or ``~/.config`` when that
    is unset or not absolute, on every platform.
    """
    home = Path.home()
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    config = Path(xdg) if xdg and Path(xdg).is_absolute() else home / ".config"
    return Machine(
        home=home,
        config_home=config,
        wsl=_is_wsl(),
        macos=sys.platform == "darwin",
        # Questions go to stderr, so --json output on stdout stays clean
        interactive=sys.stdin.isatty() and sys.stderr.isatty(),
    )


def is_dir(path: Path) -> bool:
    """A directory, and False rather than an error when a mount does not answer."""
    try:
        return path.is_dir()
    except OSError:
        return False


def _children(path: Path) -> Iterator[Path]:
    try:
        yield from sorted(path.iterdir())
    except OSError:
        return


# The user's setting


class SettingError(Exception):
    """The user's setting cannot be read or written."""


@dataclass
class Setting:
    """The user's setting: a table per kind, each the symlink's key to a folder.

    ``shared-drive`` maps a drive's name to its folder, ``drive-folder`` a
    folder's id to the folder, and ``dropbox`` holds ``root``, the Dropbox
    folder, with ``folders`` mapping a recorded folder kept somewhere else.
    """

    path: Path
    tables: dict[str, dict[str, str]] = field(default_factory=dict)
    dropbox_folders: dict[str, str] = field(default_factory=dict)

    def root(self, symlink: Symlink) -> str | None:
        return self.tables.get(symlink.kind, {}).get(symlink.key)

    def folder(self, symlink: Symlink) -> str | None:
        """A dropbox folder the user keeps outside the root, else None."""
        return (
            self.dropbox_folders.get(symlink.folder)
            if symlink.kind == "dropbox"
            else None
        )


def _strings(path: Path, name: str, table: object) -> dict[str, str]:
    if not isinstance(table, Mapping):
        raise SettingError(f"{path}: {name} is not a table")
    out: dict[str, str] = {}
    for key, value in table.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise SettingError(f"{path}: {name}.{key} is not a path")
        out[key] = value
    return out


def _from_data(path: Path, data: Mapping[str, object]) -> Setting:
    setting = Setting(path)
    for name, value in data.items():
        if name not in KINDS:
            raise SettingError(f"{path}: {name} is not one of {', '.join(KINDS)}")
        if not isinstance(value, Mapping):
            raise SettingError(f"{path}: {name} is not a table")
        table: dict[str, object] = dict(value)
        if name == "dropbox":
            if (folders := table.pop("folders", None)) is not None:
                setting.dropbox_folders = _strings(path, "dropbox.folders", folders)
            if set(table) - {"root"}:
                raise SettingError(f"{path}: dropbox holds root and folders only")
        setting.tables[name] = _strings(path, name, table)
    return setting


def load_setting(path: Path) -> Setting:
    """The user's setting, empty when the file does not exist."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Setting(path)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise SettingError(f"{path}: cannot be read: {exc}") from exc
    return _from_data(path, data)


def _quote(text: str) -> str:
    """A TOML basic string."""
    out = ['"']
    for ch in text:
        if ch in ('"', "\\"):
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _render(setting: Setting) -> str:
    lines = [_HEADER.rstrip("\n")]
    for name in KINDS:
        entries = setting.tables.get(name, {})
        if entries:
            lines += ["", f"[{name}]"]
            lines += [f"{_quote(k)} = {_quote(v)}" for k, v in sorted(entries.items())]
    if setting.dropbox_folders:
        lines += ["", "[dropbox.folders]"]
        lines += [
            f"{_quote(k)} = {_quote(v)}"
            for k, v in sorted(setting.dropbox_folders.items())
        ]
    return "\n".join(lines) + "\n"


def _filled(setting: Setting) -> dict[str, dict[str, str]]:
    return {k: v for k, v in setting.tables.items() if v}


def save_root(setting: Setting, symlink: Symlink, root: Path) -> None:
    """Record ``root`` as the symlink's root on this machine, and write the file.

    The small TOML is written by hand, and read back before it replaces the
    file, so a bad write never lands. A root that cannot be saved is taken
    back out of ``setting``, so it does not fail the next save too.
    """
    table = setting.tables.setdefault(symlink.kind, {})
    before = table.get(symlink.key)
    table[symlink.key] = str(root)
    try:
        _write(setting)
    except SettingError:
        if before is None:
            del table[symlink.key]
        else:
            table[symlink.key] = before
        raise


def _write(setting: Setting) -> None:
    text = _render(setting)
    back = _from_data(setting.path, tomllib.loads(text))
    if (_filled(back), back.dropbox_folders) != (
        _filled(setting),
        setting.dropbox_folders,
    ):
        raise SettingError(f"{setting.path}: the setting would not read back")
    try:
        # Encoded before anything is written: a folder name that is not UTF-8
        # cannot be saved, and must not leave a directory or a temporary file
        data = text.encode("utf-8")
        setting.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = setting.path.with_name(setting.path.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(setting.path)
    except (OSError, UnicodeEncodeError) as exc:
        raise SettingError(f"{setting.path}: cannot be written: {exc}") from exc


# Detection


def google_roots(machine: Machine) -> list[Path]:
    """Folders where Google Drive for desktop shows its drives.

    Under WSL, each mounted Windows drive with ``Shared drives`` or
    ``My Drive`` at its root. On macOS, the client's folders under
    ``~/Library/CloudStorage`` and the older ``~/Google Drive``.
    """
    candidates: list[Path] = []
    if machine.wsl:
        candidates += [
            p
            for p in _children(machine.mnt_root)
            if len(p.name) == 1 and p.name.isalpha()
        ]
    if machine.macos:
        cloud = machine.home / "Library" / "CloudStorage"
        candidates += [p for p in _children(cloud) if p.name.startswith("GoogleDrive")]
        candidates.append(machine.home / "Google Drive")
    return [p for p in candidates if any(is_dir(p / m) for m in DRIVE_MARKERS)]


def _info_paths(info: Path) -> list[str]:
    """The folders a Dropbox ``info.json`` names, one per account."""
    try:
        data = json.loads(info.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    return [
        account["path"]
        for account in data.values()
        if isinstance(account, dict) and isinstance(account.get("path"), str)
    ]


def _local(raw: str, machine: Machine) -> Path | None:
    """A path from a Dropbox config as this machine reaches it."""
    if found := _WINDOWS_PATH.match(raw):
        if not machine.wsl:
            return None
        letter, rest = found.groups()
        return machine.mnt_root / letter.lower() / Path(*re.split(r"[\\/]+", rest))
    return Path(raw) if raw.startswith("/") else None


def dropbox_roots(machine: Machine) -> list[Path]:
    """The Dropbox folders the client's own config names.

    ``~/.dropbox/info.json`` on Linux and macOS; under WSL also each Windows
    user's ``AppData`` copy on the ``C:`` drive, its paths read through the
    drive mounts.
    """
    infos = [machine.home / ".dropbox" / "info.json"]
    if machine.wsl:
        for user in _children(machine.mnt_root / "c" / "Users"):
            if user.name not in _NOT_USERS:
                infos += [
                    user / "AppData" / base / "Dropbox" / "info.json"
                    for base in ("Local", "Roaming")
                ]
    roots: list[Path] = []
    for info in infos:
        for raw in _info_paths(info):
            path = _local(raw, machine)
            if path is not None and path not in roots and is_dir(path):
                roots.append(path)
    return roots
