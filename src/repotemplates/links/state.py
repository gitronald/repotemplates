"""What is at a link's path, read without writing anything.

A link reads ``ok`` only when its target is a directory with something in it
and every ``expect`` path is there: an empty or mistaken target would make
every later check pass on nothing.
"""

from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from repotemplates.links.machine import DRIVE_MARKERS, is_dir
from repotemplates.links.record import Link

__all__ = [
    "BLOCKING",
    "STATES",
    "LinkState",
    "checkouts",
    "git_root",
    "git_state",
    "ignore_line",
    "inspect_link",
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
)
# Something other than a link holds the path: never moved or deleted
BLOCKING = ("real-directory", "file", "parent-link")


@dataclass(frozen=True)
class LinkState:
    """``target`` is where a symlink points, made absolute; ``raw`` is the link
    as written."""

    state: str
    target: str | None = None
    raw: str | None = None
    detail: tuple[str, ...] = ()


def tilde(raw: str) -> bool:
    """A path with a ``~`` that was never expanded, which names a directory
    called ``~``."""
    return any(part.startswith("~") for part in PurePosixPath(raw).parts)


def _parent_link(root: Path, link: Link) -> Path | None:
    """The first directory above the link, inside the repo, that is a symlink:
    a link made there would sit inside the folder it points to."""
    here = root
    for part in PurePosixPath(link.path).parts[:-1]:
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


def _absent(target: Path) -> LinkState:
    """A target that does not exist: a dropped mount, or a wrong path.

    Under a Google Drive mount, the mount is down when its root holds neither
    ``Shared drives`` nor ``My Drive``, and otherwise answers. Elsewhere, an
    empty directory as the nearest existing ancestor is what a dropped mount
    leaves. Anything else is a path that does not exist under a mount that
    answers.
    """
    nearest = _nearest(target)
    missing = LinkState(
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
            return LinkState(
                "mount-down", str(target), detail=(f"the drive is not mounted: {why}",)
            )
    if nearest != Path(nearest.anchor) and is_dir(nearest) and _empty(nearest):
        return LinkState(
            "mount-down",
            str(target),
            detail=(f"{nearest} is empty, as a mount that dropped leaves it",),
        )
    return missing


def inspect_link(root: Path, link: Link) -> LinkState:
    """The state of the link's path in the checkout at ``root``."""
    if (parent := _parent_link(root, link)) is not None:
        rel = parent.relative_to(root).as_posix()
        return LinkState(
            "parent-link",
            detail=(f"{rel} is a symlink; the link would be made inside it",),
        )
    path = root / link.path
    try:
        info = path.lstat()
    except FileNotFoundError:
        return LinkState("missing")
    except NotADirectoryError:
        return LinkState("file", detail=("a parent of the link's path is a file",))
    if stat.S_ISDIR(info.st_mode):
        return LinkState(
            "real-directory",
            detail=("a real directory is in the way; it is never moved or deleted",),
        )
    if not stat.S_ISLNK(info.st_mode):
        return LinkState("file", detail=("a file is in the way",))

    raw = os.readlink(path)
    target = Path(os.path.normpath(path.parent / raw))
    if tilde(raw):
        return LinkState(
            "tilde",
            str(target),
            raw,
            (f"the target {raw} has a ~ that was never expanded",),
        )
    try:
        target_info = os.stat(target)
    except (FileNotFoundError, NotADirectoryError):
        found = _absent(target)
        return LinkState(found.state, found.target, raw, found.detail)
    except OSError as exc:
        return LinkState(
            "mount-down",
            str(target),
            raw,
            (f"the mount does not answer: {exc.strerror or exc}",),
        )
    if not stat.S_ISDIR(target_info.st_mode):
        return LinkState(
            "not-a-directory", str(target), raw, ("the target is not a directory",)
        )
    if _empty(target):
        return LinkState("empty", str(target), raw, ("the target is empty",))
    try:
        lacking = [e for e in link.expect if not os.path.exists(target / e)]
    except OSError as exc:
        return LinkState("mount-down", str(target), raw, (str(exc),))
    if lacking:
        return LinkState(
            "expect-failed", str(target), raw, (f"lacks {', '.join(lacking)}",)
        )
    return LinkState("ok", str(target), raw)


# Git


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    except (FileNotFoundError, NotADirectoryError):
        return None


def git_root(path: Path) -> Path | None:
    """The top of the checkout ``path`` is in, or None outside git."""
    result = _git(path, "rev-parse", "--show-toplevel")
    if result is None or result.returncode != 0:
        return None
    return Path(result.stdout.strip())


def ignore_line(link: Link) -> str:
    """The ``.gitignore`` line that keeps the link out of git.

    Anchored and with no trailing slash: git sees a symlink as a file, so
    ``data/external/`` would not match it.
    """
    return f"/{link.path}"


def git_state(root: Path, link: Link, in_git: bool) -> str:
    """ignored, not ignored, tracked, or no git."""
    if not in_git:
        return "no git"
    tracked = _git(root, "ls-files", "--", link.path)
    if tracked is not None and tracked.stdout.strip():
        return "tracked"
    # check-ignore answers for an absent path, and treats a symlink as a file
    ignored = _git(root, "check-ignore", "-q", "--", link.path)
    return (
        "ignored"
        if ignored is not None and ignored.returncode == 0
        else ("not ignored")
    )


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
