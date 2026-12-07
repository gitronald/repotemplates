"""Where a link's target is on this machine.

In order, stopping at the first step that gives a folder that exists:

1. another checkout of the same repo, whose link is read and its target reused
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
from repotemplates.symlinks.record import Link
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

# Shows a question and returns the answer
Asker = Callable[[str], str]
TRIES = 3


@dataclass(frozen=True)
class Candidate:
    """A folder the link could point to.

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


def target_of(root: Path, link: Link) -> Path:
    return root / link.folder if link.folder else root


def root_of(target: Path, link: Link) -> Path | None:
    """The synced root above ``target``, when the target ends in the folder."""
    if not link.folder:
        return target
    tail = PurePosixPath(link.folder).parts
    if target.parts[-len(tail) :] != tail:
        return None
    return Path(*target.parts[: -len(tail)])


def expand(value: str, machine: Machine) -> Path | None:
    """A path from the setting or an answer, with a leading ``~`` expanded;
    None unless it is then absolute."""
    value = value.strip()
    if value == "~" or value.startswith("~/"):
        path = machine.home / value[2:]
    else:
        path = Path(value)
    return path if path.is_absolute() and not tilde(str(path)) else None


def _from_checkouts(
    link: Link, others: Sequence[Path], notes: list[str]
) -> list[Candidate]:
    found: list[Candidate] = []
    for other in others:
        path = other / link.path
        if not path.is_symlink():
            continue
        raw = os.readlink(path)
        target = Path(os.path.normpath(path.parent / raw))
        if tilde(raw):
            notes.append(f"the link in {other} has a ~ that was never expanded")
        elif is_dir(target):
            found.append(
                Candidate(
                    target, "checkout", f"the link in {other}", root_of(target, link)
                )
            )
        else:
            notes.append(
                f"the link in {other} points to {target}, which does not exist"
            )
    return found


def _from_setting(
    link: Link, setting: Setting, machine: Machine, notes: list[str]
) -> list[Candidate]:
    where = f"the setting in {setting.path}"
    if (value := setting.folder(link)) is not None:
        path = expand(value, machine)
        if path is not None and is_dir(path):
            return [Candidate(path, "setting", where)]
        notes.append(f"{where} keeps {link.folder} at {value}, which does not exist")
    if (value := setting.root(link)) is None:
        return []
    root = expand(value, machine)
    if root is None:
        notes.append(f"{where} gives {link.label} as {value}, which is not absolute")
        return []
    target = target_of(root, link)
    if is_dir(target):
        return [Candidate(target, "setting", where, root)]
    notes.append(f"{where} puts {link.label} at {root}, and {target} does not exist")
    return []


def _from_detection(link: Link, machine: Machine, notes: list[str]) -> list[Candidate]:
    # A Drive folder is found by another checkout, the setting, or asking: its
    # place under a shortcut's target, by id, is not yet checked
    if link.kind == "shared-drive" and link.drive is not None:
        roots = [g / "Shared drives" / link.drive for g in google_roots(machine)]
    elif link.kind == "dropbox":
        roots = dropbox_roots(machine)
    else:
        return []
    found: list[Candidate] = []
    for root in roots:
        target = target_of(root, link)
        if is_dir(target):
            found.append(Candidate(target, "detected", f"found at {root}", root))
        elif is_dir(root):
            notes.append(f"found {root}, which holds no {link.folder}")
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


def _question(link: Link) -> str:
    holds = f' (the one that holds "{link.folder}")' if link.folder else ""
    if link.kind == "shared-drive":
        return f"Where is {link.label} on this machine? Give the drive's folder{holds}"
    if link.kind == "drive-folder":
        return f"Where is the {link.label} on this machine? Give the folder{holds}"
    return f"Where is your Dropbox folder on this machine? Give the folder{holds}"


def _answer(link: Link, text: str, machine: Machine) -> tuple[Candidate | None, str]:
    """The candidate an answer names, or why it does not name one."""
    path = expand(text, machine)
    if path is None:
        return None, f"{text} is not an absolute path"
    if not is_dir(path):
        return None, f"{path} is not a folder"
    target = target_of(path, link)
    if is_dir(target):
        return Candidate(target, "asked", "your answer", path), ""
    # The answer may name the target itself rather than the root above it
    if (root := root_of(path, link)) is not None:
        return Candidate(path, "asked", "your answer", root), ""
    return None, f"{path} holds no {link.folder}"


def _ask(
    link: Link,
    matches: Sequence[Candidate],
    machine: Machine,
    ask: Asker,
) -> tuple[Candidate | None, str]:
    """Ask for the folder, listing the matches to choose from.

    The chosen candidate, or None with the last answer's problem, which is
    empty when the person skipped.
    """
    if matches:
        lines = [f"{link.path}: {len(matches)} folders match {link.label}:"]
        lines += [f"  {i}. {c.target} ({c.where})" for i, c in enumerate(matches, 1)]
        lines.append("Pick a number, give another folder, or leave it empty to skip")
    else:
        lines = [f"{link.path}: {_question(link)}, or leave it empty to skip"]
    problem = ""
    for _ in range(TRIES):
        text = ask("\n".join([*([problem] if problem else []), *lines])).strip()
        if not text:
            return None, ""
        if text.isdigit() and 1 <= int(text) <= len(matches):
            chosen = matches[int(text) - 1]
            return Candidate(chosen.target, "asked", chosen.where, chosen.root), ""
        candidate, problem = _answer(link, text, machine)
        if candidate is not None:
            return candidate, ""
    return None, problem


def remember(
    candidate: Candidate, link: Link, setting: Setting, notes: list[str]
) -> None:
    """Save the candidate's root to the setting, so this machine is asked once."""
    if candidate.root is None:
        notes.append(
            f"not saved to the setting: {candidate.target} does not end in "
            f"{link.folder}, so the root above it is unknown"
        )
        return
    try:
        save_root(setting, link, candidate.root)
    except SettingError as exc:
        notes.append(f"not saved: {exc}")


def resolve(
    link: Link,
    *,
    others: Sequence[Path],
    setting: Setting,
    machine: Machine,
    ask: Asker | None,
) -> Resolution:
    """The link's target on this machine. ``ask`` is None when there is no
    terminal: the run then stops at step 4, or at a choice between matches."""
    notes: list[str] = []
    steps: list[Callable[[], list[Candidate]]] = [
        lambda: _from_checkouts(link, others, notes),
        lambda: _from_setting(link, setting, machine, notes),
        lambda: _from_detection(link, machine, notes),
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
    chosen, problem = _ask(link, matches, machine, ask)
    if chosen is None:
        if problem:
            notes.append(f"no usable answer after {TRIES} tries: {problem}")
        return Resolution(
            matches=tuple(matches), notes=tuple(notes), skipped=not problem
        )
    remember(chosen, link, setting, notes)
    return Resolution(chosen, notes=tuple(notes))
