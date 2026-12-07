"""``links check`` and ``links create`` over a checkout, and their reports."""

from __future__ import annotations

import os
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path

from repotemplates.symlinks.machine import Machine, load_setting
from repotemplates.symlinks.record import RECORD, Link, RecordError, load_record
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
    LinkState,
    checkouts,
    git_root,
    git_state,
    ignore_line,
    inspect_link,
)

__all__ = [
    "CheckoutReport",
    "LinkReport",
    "check_checkout",
    "check_worktrees",
    "create_links",
    "repo_root",
]

# A link's git state that keeps one machine's path out of git
SAFE_GIT = ("ignored", "no git")


@dataclass(frozen=True)
class LinkReport:
    """One link's state after the run.

    ``action`` is set by ``create``: created, repointed, kept, blocked,
    unresolved, or failed. ``source`` is the step a made link's target came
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
    """A checkout's links. ``record`` is False when the repo has none;
    ``problems`` lists why a record cannot be used."""

    name: str
    path: str
    record: bool
    links: tuple[LinkReport, ...] = ()
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """No problem in the record, and every required link reads."""
        return not self.problems and all(lnk.ok for lnk in self.links if lnk.required)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "path": self.path,
            "record": self.record,
            "ok": self.ok,
            "problems": list(self.problems),
            "links": [lnk.to_dict() for lnk in self.links],
            "notes": list(self.notes),
        }


def repo_root(path: Path) -> Path:
    """The checkout's top when ``path`` is in git, else ``path`` itself."""
    return git_root(path) or path.resolve()


def _git_detail(link: Link, git: str) -> tuple[str, ...]:
    line = ignore_line(link)
    if git == "not ignored":
        return (f"not gitignored: add {line} to .gitignore",)
    if git == "tracked":
        return (
            "tracked in git, which carries one machine's path: run "
            f"git rm --cached -- {shlex.quote(link.path)} and add {line} to .gitignore",
        )
    return ()


def _report(
    link: Link,
    found: LinkState,
    git: str,
    *,
    action: str | None = None,
    source: str | None = None,
    extra: tuple[str, ...] = (),
) -> LinkReport:
    return LinkReport(
        path=link.path,
        kind=link.kind,
        root=link.label,
        required=link.required,
        state=found.state,
        git=git,
        target=found.target,
        action=action,
        source=source,
        detail=(*found.detail, *_git_detail(link, git), *extra),
    )


def _tilde_notes(root: Path, links: list[Link]) -> tuple[str, ...]:
    places = {root, *((root / lnk.path).parent for lnk in links)}
    return tuple(
        f"{(place / '~').relative_to(root).as_posix()} exists: a path with a ~ "
        "that was never expanded made it"
        for place in sorted(places)
        if os.path.lexists(place / "~")
    )


def _load(root: Path) -> tuple[list[Link] | None, CheckoutReport | None]:
    """The record's links, or the report that ends the run: no record, or one
    that cannot be used."""
    try:
        links = load_record(root)
    except RecordError as exc:
        return None, CheckoutReport(
            root.name, str(root), True, problems=tuple(exc.problems)
        )
    if links is None:
        return None, CheckoutReport(root.name, str(root), False)
    return links, None


def check_checkout(root: Path) -> CheckoutReport:
    """Each recorded link's state in the checkout at ``root``. Read-only."""
    links, done = _load(root)
    if links is None:
        assert done is not None
        return done
    in_git = git_root(root) is not None
    reports = tuple(
        _report(link, inspect_link(root, link), git_state(root, link, in_git))
        for link in links
    )
    return CheckoutReport(
        root.name, str(root), True, reports, (), _tilde_notes(root, links)
    )


def check_worktrees(root: Path) -> list[CheckoutReport]:
    """Every checkout of the repo, each against its own record."""
    return [check_checkout(c) for c in checkouts(root)]


def _same(a: Path, b: str | None) -> bool:
    return b is not None and os.path.realpath(a) == os.path.realpath(b)


def _make(path: Path, target: Path, *, replace: bool) -> None:
    """Make the link, or swap an existing one in a single rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not replace:
        os.symlink(target, path, target_is_directory=True)
        return
    tmp = path.with_name(f".{path.name}.links-tmp")
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(target, tmp, target_is_directory=True)
    os.replace(tmp, path)


def _unresolved(
    link: Link, res: Resolution, root: Path, *, asked: bool
) -> tuple[str, ...]:
    """Why the link has no target, and how to give it one."""
    given = f"pass --target {link.path}=PATH with the folder to link to"
    if res.skipped:
        return (*res.notes, f"skipped; {given}")
    if asked:
        return (*res.notes, given)
    command = f"repotemplates links create {shlex.quote(str(root))}"
    if res.matches:
        listed = "; ".join(f"{c.target} ({c.where})" for c in res.matches)
        return (
            *res.notes,
            f"{len(res.matches)} folders match {link.label}: {listed}",
            f"no terminal to choose on: run {command} in a terminal, or {given}",
        )
    return (
        *res.notes,
        f"{link.label} was not found on this machine",
        f"no terminal to ask on: run {command} in a terminal, or {given}",
    )


def create_links(
    root: Path,
    machine: Machine,
    *,
    ask: Asker | None,
    repoint: bool = False,
    given: dict[str, Path] | None = None,
) -> CheckoutReport:
    """Make each missing link, then report every link's state.

    A link that points elsewhere is replaced only with ``repoint``. Something
    other than a link at the path, a parent that is a symlink, and a path git
    does not ignore stop that link: nothing is moved, deleted, or tracked.
    ``given`` maps a link's path to its target, in place of resolution.
    """
    links, done = _load(root)
    if links is None:
        assert done is not None
        return done
    given = given or {}
    if unknown := sorted(set(given) - {lnk.path for lnk in links}):
        problems = tuple(
            f"--target {p}: {RECORD} records no link there" for p in unknown
        )
        return CheckoutReport(root.name, str(root), True, problems=problems)
    setting = load_setting(machine.setting_path)
    in_git = git_root(root) is not None
    here = os.path.realpath(root)
    others = (
        [c for c in checkouts(root) if os.path.realpath(c) != here] if in_git else []
    )

    reports: list[LinkReport] = []
    for link in links:
        found = inspect_link(root, link)
        git = git_state(root, link, in_git)
        is_link = found.state not in ("missing", *BLOCKING)

        def done(action: str, *extra: str, source: str | None = None) -> None:
            # The checks, read again after any write
            after = inspect_link(root, link)
            again = git_state(root, link, in_git)
            reports.append(
                _report(link, after, again, action=action, source=source, extra=extra)
            )

        if found.state in BLOCKING or git not in SAFE_GIT:
            done("blocked")
            continue
        if link.path in given:
            target = given[link.path]
            res = Resolution(
                Candidate(target, "given", "--target", root_of(target, link))
            )
        else:
            res = resolve(
                link,
                others=others,
                setting=setting,
                machine=machine,
                ask=ask if (repoint or not is_link) else None,
            )
        chosen = res.chosen
        if chosen is None and is_link:
            done("kept", *(res.notes if found.state != "ok" else ()))
        elif chosen is None:
            done("unresolved", *_unresolved(link, res, root, asked=ask is not None))
        elif is_link and _same(chosen.target, found.target):
            done("kept")
        elif is_link and not repoint:
            hint = f"{chosen.where} gives {chosen.target}; pass --repoint to use it"
            done("kept", hint)
        else:
            notes = list(res.notes)
            if chosen.source == "given":
                remember(chosen, link, setting, notes)
            try:
                _make(root / link.path, chosen.target, replace=is_link)
            except OSError as exc:
                done("failed", f"the link could not be made: {exc}")
                continue
            action = "repointed" if is_link else "created"
            done(action, chosen.where, *notes, source=chosen.source)
    return CheckoutReport(
        root.name, str(root), True, tuple(reports), (), _tilde_notes(root, links)
    )
