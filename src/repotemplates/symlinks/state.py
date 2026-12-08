"""What is at a symlink's path, read without writing anything.

A symlink reads ``ok`` only when its target is a directory with something in it
and every ``expect`` path is there: an empty or mistaken target would make
every later check pass on nothing.
"""

from __future__ import annotations

import errno
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from repotemplates.symlinks.machine import DRIVE_MARKERS, is_dir
from repotemplates.symlinks.record import Symlink

__all__ = [
    "BLOCKING",
    "STATES",
    "SymlinkState",
    "checkouts",
    "git_checkout",
    "git_root",
    "git_state",
    "ignore_line",
    "inspect_symlink",
    "tilde",
]

# ok, nothing there, the symlink states, then what is in the way
STATES = (
    "ok",
    "missing",
    "mount-down",
    "target-missing",
    "tilde",
    "not-a-directory",
    "empty",
    "expect-failed",
    "real-directory",
    "file",
    "parent-link",
    "unreadable",
)
# What a .gitignore pattern reads specially inside a path
_GLOB = re.compile(r"[\\\[\]*?]")
# Directories that hold mount points, and ones that hold them a level down,
# under a folder per user. A dropped mount leaves its mount point empty
MOUNT_DIRS = (Path("/mnt"), Path("/media"), Path("/Volumes"))
USER_MOUNT_DIRS = (Path("/media"), Path("/run/media"))
# Something other than a symlink holds the path, or the path cannot be read:
# never moved or deleted
BLOCKING = ("real-directory", "file", "parent-link", "unreadable")


@dataclass(frozen=True)
class SymlinkState:
    """``target`` is where a symlink points, made absolute; ``raw`` is the symlink
    as written."""

    state: str
    target: str | None = None
    raw: str | None = None
    detail: tuple[str, ...] = ()


def tilde(raw: str) -> bool:
    """A path with a leading ``~`` that was never expanded, which names a
    directory called ``~`` beside the symlink. A ``~`` further down the path
    is a folder's own name."""
    parts = PurePosixPath(raw).parts
    return bool(parts) and parts[0].startswith("~")


def _parent_link(root: Path, symlink: Symlink) -> Path | None:
    """The first directory above the symlink, inside the repo, that is a symlink:
    a symlink made there would sit inside the folder it points to."""
    here = root
    for part in PurePosixPath(symlink.path).parts[:-1]:
        here = here / part
        if here.is_symlink():
            return here
    return None


def _nearest(path: Path) -> Path:
    """The deepest ancestor of ``path`` that exists."""
    here = path.parent
    while not os.path.lexists(here) and here != here.parent:
        here = here.parent
    return here


def _empty(path: Path) -> bool:
    try:
        with os.scandir(path) as entries:
            return next(entries, None) is None
    except OSError:
        return False


def _mount_point(path: Path) -> bool:
    """Whether ``path`` is where a mount belongs."""
    return path.parent in MOUNT_DIRS or path.parent.parent in USER_MOUNT_DIRS


def _absent(target: Path) -> SymlinkState:
    """A target that does not exist: a dropped mount, or a wrong path.

    Under a Google Drive mount, the mount is down when its root holds neither
    ``Shared drives`` nor ``My Drive``, and otherwise answers. Elsewhere, an
    empty mount point as the nearest existing ancestor is what a dropped mount
    leaves. Anything else is a path that does not exist under a mount that
    answers, an ordinary empty folder included.
    """
    nearest = _nearest(target)
    missing = SymlinkState(
        "target-missing",
        str(target),
        detail=(f"the target does not exist; the path exists up to {nearest}",),
    )
    parts = target.parts
    for i, part in enumerate(parts[1:], start=1):
        if part in DRIVE_MARKERS:
            mount = Path(*parts[:i])
            if any(is_dir(mount / m) for m in DRIVE_MARKERS):
                return missing
            why = f"{mount} holds neither {' nor '.join(DRIVE_MARKERS)}"
            return SymlinkState(
                "mount-down", str(target), detail=(f"the drive is not mounted: {why}",)
            )
    if is_dir(nearest) and _empty(nearest):
        if _mount_point(nearest):
            return SymlinkState(
                "mount-down",
                str(target),
                detail=(f"{nearest} is empty, as a mount that dropped leaves it",),
            )
        return SymlinkState(
            "target-missing",
            str(target),
            detail=(
                f"the target does not exist; {nearest}, the nearest folder "
                "that does, is empty",
            ),
        )
    return missing


def inspect_symlink(root: Path, symlink: Symlink) -> SymlinkState:
    """The state of the symlink's path in the checkout at ``root``."""
    if (parent := _parent_link(root, symlink)) is not None:
        rel = parent.relative_to(root).as_posix()
        return SymlinkState(
            "parent-link",
            detail=(f"{rel} is a symlink; the symlink would be made inside it",),
        )
    path = root / symlink.path
    try:
        info = path.lstat()
    except FileNotFoundError:
        return SymlinkState("missing")
    except NotADirectoryError:
        return SymlinkState(
            "file", detail=("a parent of the symlink's path is a file",)
        )
    except OSError as exc:
        return SymlinkState(
            "unreadable",
            detail=(f"the symlink's path cannot be read: {exc.strerror or exc}",),
        )
    if stat.S_ISDIR(info.st_mode):
        return SymlinkState(
            "real-directory",
            detail=("a real directory is in the way; it is never moved or deleted",),
        )
    if not stat.S_ISLNK(info.st_mode):
        return SymlinkState("file", detail=("a file is in the way",))

    raw = os.readlink(path)
    target = Path(os.path.normpath(path.parent / raw))
    if tilde(raw):
        return SymlinkState(
            "tilde",
            str(target),
            raw,
            (f"the target {raw} has a ~ that was never expanded",),
        )
    try:
        target_info = os.stat(target)
    except (FileNotFoundError, NotADirectoryError):
        found = _absent(target)
        return SymlinkState(found.state, found.target, raw, found.detail)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return SymlinkState(
                "target-missing",
                str(target),
                raw,
                ("the symlink loops back on itself",),
            )
        return SymlinkState(
            "mount-down",
            str(target),
            raw,
            (f"the mount does not answer: {exc.strerror or exc}",),
        )
    if not stat.S_ISDIR(target_info.st_mode):
        return SymlinkState(
            "not-a-directory", str(target), raw, ("the target is not a directory",)
        )
    if _empty(target):
        return SymlinkState("empty", str(target), raw, ("the target is empty",))
    try:
        lacking = [e for e in symlink.expect if not os.path.exists(target / e)]
    except OSError as exc:
        return SymlinkState("mount-down", str(target), raw, (str(exc),))
    if lacking:
        return SymlinkState(
            "expect-failed", str(target), raw, (f"lacks {', '.join(lacking)}",)
        )
    return SymlinkState("ok", str(target), raw)


# Git


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            # git's own words are read below, so they must not be translated
            env={**os.environ, "LC_ALL": "C"},
        )
    except (FileNotFoundError, NotADirectoryError):
        return None


def git_checkout(path: Path) -> tuple[Path | None, str | None]:
    """The top of the checkout ``path`` is in, and why git could not say.

    Both are None outside git: no git on the machine and a path outside any
    repository are answers, not errors. Anything else (a damaged ``.git``, a
    repository git refuses to read) gives no top and git's own message, since
    it leaves the ignore check unanswered, which must not read as ``no git``.
    """
    result = _git(path, "rev-parse", "--show-toplevel")
    if result is None:
        return None, None
    if result.returncode == 0:
        return Path(result.stdout.strip()), None
    message = result.stderr.strip()
    if "not a git repository" in message:
        return None, None
    first = message.splitlines()[0] if message else f"exit {result.returncode}"
    return None, first.removeprefix("fatal: ")


def git_root(path: Path) -> Path | None:
    """The top of the checkout ``path`` is in, or None outside git."""
    return git_checkout(path)[0]


def ignore_line(symlink: Symlink) -> str:
    """The ``.gitignore`` line that keeps the symlink out of git.

    Anchored and with no trailing slash: git sees a symlink as a file, so
    ``data/external/`` would not match it. What a pattern reads specially (a
    glob character, a backslash, a trailing space) is escaped, so the line
    matches the path itself.
    """
    escaped = _GLOB.sub(r"\\\g<0>", symlink.path)
    stripped = escaped.rstrip(" ")
    return "/" + stripped + "\\ " * (len(escaped) - len(stripped))


def git_state(
    root: Path, symlink: Symlink, in_git: bool, *, error: str | None = None
) -> str:
    """ignored, not ignored, tracked, no git, or git failed.

    ``error`` is why git could not read the repository, from ``git_checkout``.
    """
    if error is not None:
        return "git failed"
    if not in_git:
        return "no git"
    # Literal: a glob character in the path must not match another tracked file
    tracked = _git(root, "--literal-pathspecs", "ls-files", "--", symlink.path)
    if tracked is not None and tracked.stdout.strip():
        return "tracked"
    # check-ignore answers for an absent path, and treats a symlink as a file.
    # It reads the path as a pattern too, and says nothing of one that matches
    # a tracked file; the path itself is not tracked, so the index is left out
    ignored = _git(root, "check-ignore", "-q", "--no-index", "--", symlink.path)
    if ignored is not None and ignored.returncode == 0:
        return "ignored"
    return "not ignored"


def checkouts(root: Path) -> list[Path]:
    """Every checkout of the repo ``root`` belongs to, the main one first.

    A bare main repository and a worktree whose directory is gone are left out.
    """
    result = _git(root, "worktree", "list", "--porcelain")
    if result is None or result.returncode != 0:
        return [root]
    found: list[Path] = []
    for block in result.stdout.strip().split("\n\n"):
        lines = block.splitlines()
        if not lines or not lines[0].startswith("worktree "):
            continue
        if "bare" in lines or any(line.startswith("prunable") for line in lines):
            continue
        path = Path(lines[0].removeprefix("worktree "))
        if path.is_dir():
            found.append(path)
    return found or [root]
