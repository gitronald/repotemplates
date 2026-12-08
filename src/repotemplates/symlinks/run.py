"""``symlink check`` and ``symlink create`` over a checkout, and their reports."""

from __future__ import annotations

import os
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path

from repotemplates.symlinks.machine import Machine, load_setting
from repotemplates.symlinks.record import RECORD, RecordError, Symlink, load_record
from repotemplates.symlinks.resolve import (
    Asker,
    Candidate,
    Resolution,
    remember,
    resolve,
    root_of,
)
from repotemplates.symlinks.state import (
    BLOCKING,
    SymlinkState,
    checkouts,
    git_error,
    git_root,
    git_state,
    ignore_line,
    inspect_symlink,
)

__all__ = [
    "CheckoutReport",
    "SymlinkReport",
    "check_checkout",
    "check_worktrees",
    "create_symlinks",
    "repo_root",
]

# A symlink's git state that keeps one machine's path out of git
SAFE_GIT = ("ignored", "no git")


@dataclass(frozen=True)
class SymlinkReport:
    """One symlink's state after the run.

    ``action`` is set by ``create``: created, repointed, kept, blocked,
    unresolved, or failed. ``source`` is the step a made symlink's target came
    from: checkout, setting, detected, asked, or given.
    """

    path: str
    kind: str
    root: str
    required: bool
    state: str
    git: str
    target: str | None = None
    action: str | None = None
    source: str | None = None
    detail: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.state == "ok" and self.git in SAFE_GIT

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "ok": self.ok}


@dataclass(frozen=True)
class CheckoutReport:
    """A checkout's symlinks. ``record`` is False when the repo has none;
    ``problems`` lists why a record cannot be used."""

    name: str
    path: str
    record: bool
    symlinks: tuple[SymlinkReport, ...] = ()
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """No problem in the record, and every required symlink reads."""
        return not self.problems and all(
            lnk.ok for lnk in self.symlinks if lnk.required
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "path": self.path,
            "record": self.record,
            "ok": self.ok,
            "problems": list(self.problems),
            "symlinks": [lnk.to_dict() for lnk in self.symlinks],
            "notes": list(self.notes),
        }


def repo_root(path: Path) -> Path:
    """The checkout's top when ``path`` is in git, else ``path`` itself."""
    return git_root(path) or path.resolve()


def _git_detail(symlink: Symlink, git: str, error: str | None) -> tuple[str, ...]:
    line = ignore_line(symlink)
    if git == "git failed":
        return (f"git could not say whether the path is ignored: {error}",)
    if git == "not ignored":
        return (f"not gitignored: add {line} to .gitignore",)
    if git == "tracked":
        return (
            "tracked in git, which carries one machine's path: run git rm "
            f"--cached -- {shlex.quote(symlink.path)} and add {line} to .gitignore",
        )
    return ()


def _report(
    symlink: Symlink,
    found: SymlinkState,
    git: str,
    *,
    action: str | None = None,
    source: str | None = None,
    extra: tuple[str, ...] = (),
    error: str | None = None,
) -> SymlinkReport:
    # Below a symlinked directory git cannot say whether the path is ignored,
    # so an ignore line is not what the row needs
    hint = () if found.state == "parent-link" else _git_detail(symlink, git, error)
    return SymlinkReport(
        path=symlink.path,
        kind=symlink.kind,
        root=symlink.label,
        required=symlink.required,
        state=found.state,
        git=git,
        target=found.target,
        action=action,
        source=source,
        detail=(*found.detail, *hint, *extra),
    )


def _tilde_notes(root: Path, symlinks: list[Symlink]) -> tuple[str, ...]:
    places = {root, *((root / lnk.path).parent for lnk in symlinks)}
    return tuple(
        f"{(place / '~').relative_to(root).as_posix()} exists: a path with a ~ "
        "that was never expanded made it"
        for place in sorted(places)
        if os.path.lexists(place / "~")
    )


def _load(root: Path) -> tuple[list[Symlink] | None, CheckoutReport | None]:
    """The record's symlinks, or the report that ends the run: no record, or one
    that cannot be used."""
    try:
        symlinks = load_record(root)
    except RecordError as exc:
        return None, CheckoutReport(
            root.name, str(root), True, problems=tuple(exc.problems)
        )
    if symlinks is None:
        return None, CheckoutReport(root.name, str(root), False)
    return symlinks, None


def check_checkout(root: Path) -> CheckoutReport:
    """Each recorded symlink's state in the checkout at ``root``. Read-only."""
    symlinks, done = _load(root)
    if symlinks is None:
        assert done is not None
        return done
    in_git = git_root(root) is not None
    error = git_error(root)
    reports = tuple(
        _report(
            symlink,
            inspect_symlink(root, symlink),
            git_state(root, symlink, in_git, failed=error is not None),
            error=error,
        )
        for symlink in symlinks
    )
    return CheckoutReport(
        root.name, str(root), True, reports, (), _tilde_notes(root, symlinks)
    )


def check_worktrees(root: Path) -> list[CheckoutReport]:
    """Every checkout of the repo, each against its own record."""
    return [check_checkout(c) for c in checkouts(root)]


def _same(a: Path, b: str | None) -> bool:
    return b is not None and os.path.realpath(a) == os.path.realpath(b)


def _make(path: Path, target: Path, *, replace: bool) -> None:
    """Make the symlink, or swap an existing one in a single rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not replace:
        os.symlink(target, path, target_is_directory=True)
        return
    tmp = path.with_name(f".{path.name}.symlink-tmp")
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(target, tmp, target_is_directory=True)
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _unresolved(
    symlink: Symlink, res: Resolution, root: Path, *, asked: bool
) -> tuple[str, ...]:
    """Why the symlink has no target, and how to give it one."""
    given = f"pass --target {symlink.path}=FOLDER with the folder to link to"
    if res.skipped:
        return (*res.notes, f"skipped; {given}")
    if asked:
        return (*res.notes, given)
    command = f"repotemplates symlink create {shlex.quote(str(root))}"
    if res.matches:
        listed = "; ".join(f"{c.target} ({c.where})" for c in res.matches)
        return (
            *res.notes,
            f"{len(res.matches)} folders match {symlink.label}: {listed}",
            f"no terminal to choose on: run {command} in a terminal, or {given}",
        )
    return (
        *res.notes,
        f"{symlink.label} was not found on this machine",
        f"no terminal to ask on: run {command} in a terminal, or {given}",
    )


def create_symlinks(
    root: Path,
    machine: Machine,
    *,
    ask: Asker | None,
    repoint: bool = False,
    given: dict[str, Path] | None = None,
) -> CheckoutReport:
    """Make each missing symlink, then report every symlink's state.

    A symlink that points elsewhere is replaced only with ``repoint``. Something
    other than a symlink at the path, a parent that is a symlink, and a path git
    does not ignore stop that symlink: nothing is moved, deleted, or tracked.
    ``given`` maps a symlink's path to its target, in place of resolution.
    """
    symlinks, done = _load(root)
    if symlinks is None:
        assert done is not None
        return done
    given = given or {}
    if unknown := sorted(set(given) - {lnk.path for lnk in symlinks}):
        problems = tuple(
            f"--target {p}: {RECORD} records no symlink there" for p in unknown
        )
        return CheckoutReport(root.name, str(root), True, problems=problems)
    setting = load_setting(machine.setting_path)
    in_git = git_root(root) is not None
    error = git_error(root)
    here = os.path.realpath(root)
    others = (
        [c for c in checkouts(root) if os.path.realpath(c) != here] if in_git else []
    )

    reports: list[SymlinkReport] = []
    for symlink in symlinks:
        found = inspect_symlink(root, symlink)
        git = git_state(root, symlink, in_git, failed=error is not None)
        is_symlink = found.state not in ("missing", *BLOCKING)

        def done(action: str, *extra: str, source: str | None = None) -> None:
            # The checks, read again after any write
            after = inspect_symlink(root, symlink)
            again = git_state(root, symlink, in_git, failed=error is not None)
            reports.append(
                _report(
                    symlink,
                    after,
                    again,
                    action=action,
                    source=source,
                    extra=extra,
                    error=error,
                )
            )

        if found.state in BLOCKING or git not in SAFE_GIT:
            done("blocked")
            continue
        if symlink.path in given:
            target = given[symlink.path]
            res = Resolution(
                Candidate(target, "given", "--target", root_of(target, symlink))
            )
        else:
            res = resolve(
                symlink,
                others=others,
                setting=setting,
                machine=machine,
                ask=ask if (repoint or not is_symlink) else None,
            )
        chosen = res.chosen
        if chosen is None and is_symlink:
            done("kept", *(res.notes if found.state != "ok" else ()))
        elif chosen is None:
            done("unresolved", *_unresolved(symlink, res, root, asked=ask is not None))
        elif is_symlink and _same(chosen.target, found.target):
            done("kept")
        elif is_symlink and not repoint:
            hint = f"{chosen.where} gives {chosen.target}; pass --repoint to use it"
            done("kept", hint)
        else:
            try:
                _make(root / symlink.path, chosen.target, replace=is_symlink)
            except OSError as exc:
                done("failed", f"the symlink could not be made: {exc}")
                continue
            # Saved only once the symlink is made, so a failed run leaves no root
            notes = list(res.notes)
            if chosen.source == "given":
                remember(chosen, symlink, setting, notes)
            action = "repointed" if is_symlink else "created"
            done(action, chosen.where, *notes, source=chosen.source)
    return CheckoutReport(
        root.name, str(root), True, tuple(reports), (), _tilde_notes(root, symlinks)
    )
