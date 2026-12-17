"""Where a symlink's target is on this machine.

In order, stopping at the first step that gives a folder that exists:

1. another checkout of the same repo, whose symlink is read and its target reused
2. the user's setting
3. detection of the sync clients' usual folders
4. asking, when there is a terminal, and saving the answer to the setting

More than one match at a step is listed and asked about, never guessed.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from repotemplates.symlinks.machine import (
    Machine,
    Setting,
    SettingError,
    dropbox_roots,
    google_roots,
    is_dir,
    save_root,
)
from repotemplates.symlinks.record import Symlink
from repotemplates.symlinks.state import tilde

__all__ = [
    "Asker",
    "Candidate",
    "Resolution",
    "expand",
    "remember",
    "resolve",
    "root_of",
    "target_of",
]

# Under a Drive mount's root, beside My Drive
SHORTCUT_TARGETS = ".shortcut-targets-by-id"
# Shows a question and returns the answer
Asker = Callable[[str], str]
TRIES = 3


@dataclass(frozen=True)
class Candidate:
    """A folder the symlink could point to.

    ``source`` is the step that found it: checkout, setting, detected, asked,
    or given. ``root`` is the synced root it lies under, which is what the
    setting records, when that is known.
    """

    target: Path
    source: str
    where: str
    root: Path | None = None


@dataclass(frozen=True)
class Resolution:
    """The chosen candidate, or the matches and notes that explain why none."""

    chosen: Candidate | None = None
    matches: tuple[Candidate, ...] = ()
    notes: tuple[str, ...] = ()
    skipped: bool = False


def target_of(root: Path, symlink: Symlink) -> Path:
    return root / symlink.folder if symlink.folder else root


def root_of(target: Path, symlink: Symlink) -> Path | None:
    """The synced root above ``target``, when the target ends in the folder."""
    if not symlink.folder:
        return target
    tail = PurePosixPath(symlink.folder).parts
    if target.parts[-len(tail) :] != tail:
        return None
    return Path(*target.parts[: -len(tail)])


def expand(value: str, machine: Machine) -> Path | None:
    """A path from the setting or an answer, with a leading ``~`` expanded;
    None unless it is then absolute (``~someone/x`` is not)."""
    value = value.strip()
    if value == "~" or value.startswith("~/"):
        path = machine.home / value[2:]
    else:
        path = Path(value)
    return path if path.is_absolute() else None


def _from_checkouts(
    symlink: Symlink, others: Sequence[Path], notes: list[str]
) -> list[Candidate]:
    found: list[Candidate] = []
    for other in others:
        path = other / symlink.path
        if not path.is_symlink():
            continue
        raw = os.readlink(path)
        target = Path(os.path.normpath(path.parent / raw))
        if target.is_relative_to(other):
            # A relative symlink, or one through another of that checkout's
            # symlinks: follow it to the folder, so this checkout's symlink
            # does not run through the other checkout
            target = Path(os.path.realpath(target))
        if tilde(raw):
            notes.append(f"the symlink in {other} has a ~ that was never expanded")
        elif target.is_relative_to(os.path.realpath(other)):
            notes.append(
                f"the symlink in {other} points inside that checkout, at {target}"
            )
        elif is_dir(target):
            found.append(
                Candidate(
                    target,
                    "checkout",
                    f"the symlink in {other}",
                    root_of(target, symlink),
                )
            )
        else:
            notes.append(
                f"the symlink in {other} points to {target}, which does not exist"
            )
    return found


def _from_setting(
    symlink: Symlink, setting: Setting, machine: Machine, notes: list[str]
) -> list[Candidate]:
    where = f"the setting in {setting.path}"
    if (value := setting.folder(symlink)) is not None:
        path = expand(value, machine)
        if path is not None and is_dir(path):
            return [Candidate(path, "setting", where)]
        notes.append(f"{where} keeps {symlink.folder} at {value}, which does not exist")
    if (value := setting.root(symlink)) is None:
        return []
    root = expand(value, machine)
    if root is None:
        notes.append(f"{where} gives {symlink.label} as {value}, which is not absolute")
        return []
    target = target_of(root, symlink)
    if is_dir(target):
        return [Candidate(target, "setting", where, root)]
    notes.append(f"{where} puts {symlink.label} at {root}, and {target} does not exist")
    return []


def _from_detection(
    symlink: Symlink, machine: Machine, notes: list[str]
) -> list[Candidate]:
    if symlink.kind == "shared-drive" and symlink.drive is not None:
        roots = [g / "Shared drives" / symlink.drive for g in google_roots(machine)]
    elif symlink.kind == "drive-folder" and symlink.folder_id and symlink.name:
        # Where the client puts a folder someone else shared, once a shortcut
        # to it is in My Drive. Under WSL the directories above the name
        # refuse a listing (macOS lists them), so the path is tried whole on
        # every platform. A folder in its owner's own
        # My Drive has no such path, and comes from a checkout, the setting,
        # or asking. A name is a label and may hold a slash; only one that is
        # a single path component is tried, so it cannot lead out of the id
        if PurePosixPath(symlink.name).parts != (symlink.name,) or (
            symlink.name in (".", "..") or "\\" in symlink.name
        ):
            return []
        roots = [
            g / SHORTCUT_TARGETS / symlink.folder_id / symlink.name
            for g in google_roots(machine)
        ]
    elif symlink.kind == "dropbox":
        roots = dropbox_roots(machine)
    else:
        return []
    found: list[Candidate] = []
    for root in roots:
        target = target_of(root, symlink)
        if is_dir(target):
            found.append(Candidate(target, "detected", f"found at {root}", root))
        elif is_dir(root):
            notes.append(f"found {root}, which holds no {symlink.folder}")
    return found


def _distinct(candidates: list[Candidate]) -> list[Candidate]:
    seen: set[str] = set()
    out: list[Candidate] = []
    for c in candidates:
        key = os.path.realpath(c.target)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _question(symlink: Symlink) -> str:
    holds = f' (the one that holds "{symlink.folder}")' if symlink.folder else ""
    if symlink.kind == "shared-drive":
        return (
            f"Where is {symlink.label} on this machine? Give the drive's folder{holds}"
        )
    if symlink.kind == "drive-folder":
        return f"Where is the {symlink.label} on this machine? Give the folder{holds}"
    return f"Where is your Dropbox folder on this machine? Give the folder{holds}"


def _answer(
    symlink: Symlink, text: str, machine: Machine
) -> tuple[Candidate | None, str]:
    """The candidate an answer names, or why it does not name one."""
    path = expand(text, machine)
    if path is None:
        return None, f"{text} is not an absolute path"
    if not is_dir(path):
        return None, f"{path} is not a folder"
    target = target_of(path, symlink)
    if is_dir(target):
        return Candidate(target, "asked", "your answer", path), ""
    # The answer may name the target itself rather than the root above it
    if (root := root_of(path, symlink)) is not None:
        return Candidate(path, "asked", "your answer", root), ""
    return None, f"{path} holds no {symlink.folder}"


def _ask(
    symlink: Symlink,
    matches: Sequence[Candidate],
    machine: Machine,
    ask: Asker,
) -> tuple[Candidate | None, str]:
    """Ask for the folder, listing the matches to choose from.

    The chosen candidate, or None with the last answer's problem, which is
    empty when the person skipped.
    """
    if matches:
        lines = [f"{symlink.path}: {len(matches)} folders match {symlink.label}:"]
        lines += [f"  {i}. {c.target} ({c.where})" for i, c in enumerate(matches, 1)]
        lines.append("Pick a number, give another folder, or leave it empty to skip")
    else:
        lines = [f"{symlink.path}: {_question(symlink)}, or leave it empty to skip"]
    problem = ""
    for _ in range(TRIES):
        text = ask("\n".join([*([problem] if problem else []), *lines])).strip()
        if not text:
            return None, ""
        # ASCII only: isdigit() is true of characters int() refuses
        if text.isascii() and text.isdigit() and 1 <= int(text) <= len(matches):
            chosen = matches[int(text) - 1]
            return Candidate(chosen.target, "asked", chosen.where, chosen.root), ""
        candidate, problem = _answer(symlink, text, machine)
        if candidate is not None:
            return candidate, ""
    return None, problem


def remember(
    candidate: Candidate, symlink: Symlink, setting: Setting, notes: list[str]
) -> None:
    """Save the candidate's root to the setting, so this machine is asked once."""
    if candidate.root is None:
        notes.append(
            f"not saved to the setting: {candidate.target} does not end in "
            f"{symlink.folder}, so the root above it is unknown"
        )
        return
    try:
        save_root(setting, symlink, candidate.root)
    except SettingError as exc:
        notes.append(f"not saved: {exc}")


def resolve(
    symlink: Symlink,
    *,
    others: Sequence[Path],
    setting: Setting,
    machine: Machine,
    ask: Asker | None,
) -> Resolution:
    """The symlink's target on this machine. ``ask`` is None when there is no
    terminal: the run then stops at step 4, or at a choice between matches."""
    notes: list[str] = []
    steps: list[Callable[[], list[Candidate]]] = [
        lambda: _from_checkouts(symlink, others, notes),
        lambda: _from_setting(symlink, setting, machine, notes),
        lambda: _from_detection(symlink, machine, notes),
    ]
    matches: list[Candidate] = []
    for step in steps:
        matches = _distinct(step())
        if len(matches) == 1:
            return Resolution(matches[0], notes=tuple(notes))
        if matches:
            break
    if ask is None:
        return Resolution(matches=tuple(matches), notes=tuple(notes))
    chosen, problem = _ask(symlink, matches, machine, ask)
    if chosen is None:
        if problem:
            notes.append(f"no usable answer after {TRIES} tries: {problem}")
        return Resolution(
            matches=tuple(matches), notes=tuple(notes), skipped=not problem
        )
    remember(chosen, symlink, setting, notes)
    return Resolution(chosen, notes=tuple(notes))
