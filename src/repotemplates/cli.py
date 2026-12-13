"""The repotemplates command line.

``check``, ``upgrade``, ``stamp``, ``init``, ``path``, ``version``, and the
``symlink`` group are defined here; ``skill`` and ``install`` come from
:func:`pkgskills.register`, which mounts them from
:data:`repotemplates.host.HOST`.
"""

from __future__ import annotations

import json
import subprocess
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Annotated

import typer
from pkgskills import register

from repotemplates import paths
from repotemplates.check import check_fleet, check_repo
from repotemplates.host import HOST
from repotemplates.manifest import load_manifest
from repotemplates.render import render_fleet, render_repo, render_upgrade
from repotemplates.symlinks.machine import (
    Machine,
    SettingError,
    current_machine,
    is_dir,
)
from repotemplates.symlinks.render import render_checkout, render_checkouts
from repotemplates.symlinks.resolve import expand
from repotemplates.symlinks.run import (
    CheckoutReport,
    check_checkout,
    check_worktrees,
    create_symlinks,
    repo_root,
)
from repotemplates.upgrade import UpgradePlan, apply, dirty, plan_stamp, plan_upgrade
from repotemplates.versions import is_prerelease

__all__ = ["app", "main"]

app = typer.Typer(
    name="repotemplates",
    help="Scaffold repos from the repotemplates template and check repos against it.",
    no_args_is_help=True,
    add_completion=False,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"repotemplates {paths.version()}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show the installed repotemplates version and exit.",
        ),
    ] = False,
) -> None:
    """Scaffold repos from the repotemplates template and check repos against it."""


def _require_dir(path: Path) -> None:
    if not path.is_dir():
        raise typer.BadParameter(f"not a directory: {path}")


def _hold_prerelease(
    plan: UpgradePlan, installed: str, *, verb: str, allowed: bool, dry_run: bool
) -> None:
    """Refuse to write a prerelease's stamp unless ``allowed``.

    A checkout or an alpha install would stamp consumers with a release that
    never shipped. A dry run still shows the plan, with a note.
    """
    if allowed or plan.refused is not None or not is_prerelease(installed):
        return
    note = f"{installed} is a prerelease; pass --prerelease to {verb} it anyway"
    if dry_run:
        plan.stamp_reason += f" ({note})"
    else:
        plan.refused = note


def _print_plan(plan: UpgradePlan, *, as_json: bool, dry_run: bool) -> None:
    """Print the plan, and exit 2 when it was refused."""
    if as_json:
        typer.echo(json.dumps({**plan.to_dict(), "dry_run": dry_run}, indent=2))
    else:
        typer.echo(render_upgrade(plan, dry_run=dry_run))
    if plan.refused is not None:
        raise typer.Exit(2)


@app.command()
def check(
    repo: Annotated[
        Path | None, typer.Argument(help="Repo to check (default: .).")
    ] = None,
    repos_dir: Annotated[
        Path | None,
        typer.Option(help="Check every clone directly under this directory."),
    ] = None,
    all_repos: Annotated[
        bool, typer.Option("--all", help="With --repos-dir, include unstamped repos.")
    ] = False,
    include_archived: Annotated[
        bool, typer.Option(help="With --repos-dir, include *-archive repos.")
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option(
            "--json", help="Print JSON: an object for one repo, an array for a fleet."
        ),
    ] = False,
    markdown: Annotated[bool, typer.Option(help="Print Markdown tables.")] = False,
) -> None:
    """Compare a repo's template-owned files with the template (read-only).

    Reports the repo's template stamp and how its template-owned files compare
    with this release's template and every earlier release. Exits 0 when
    everything is current, 1 when anything differs, 2 on a usage error.
    """
    if repo is not None and repos_dir is not None:
        raise typer.BadParameter("check takes a repo or --repos-dir, not both")
    if repos_dir is None and (all_repos or include_archived):
        raise typer.BadParameter("--all and --include-archived need --repos-dir")
    if as_json and markdown:
        raise typer.BadParameter("--json and --markdown are exclusive")
    target = repos_dir or repo or Path(".")
    _require_dir(target)

    template, manifest, installed = (
        paths.template_root(),
        load_manifest(),
        paths.version(),
    )
    if repos_dir is not None:
        reports = check_fleet(
            repos_dir,
            template,
            manifest,
            installed,
            include_unstamped=all_repos,
            include_archived=include_archived,
        )
        if as_json:
            typer.echo(json.dumps([r.to_dict() for r in reports], indent=2))
        else:
            typer.echo(render_fleet(reports, markdown=markdown))
        # An empty fleet is not a current one: exit 1, so a wrong path fails a script
        if not (reports and all(r.current for r in reports)):
            raise typer.Exit(1)
        return

    report = check_repo(target, template, manifest, installed)
    if as_json:
        typer.echo(json.dumps(report.to_dict(), indent=2))
    else:
        typer.echo(render_repo(report, markdown=markdown))
    if not report.current:
        raise typer.Exit(1)


@app.command()
def upgrade(
    repo: Annotated[Path, typer.Argument(help="Repo to upgrade (default: .).")] = Path(
        "."
    ),
    dry_run: Annotated[
        bool, typer.Option(help="Print what would change, and write nothing.")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    allow_dirty: Annotated[
        bool,
        typer.Option(help="Write over tracked files with uncommitted changes."),
    ] = False,
    prerelease: Annotated[
        bool,
        typer.Option(help="Apply this release even though it is a prerelease."),
    ] = False,
    no_stamp: Annotated[
        bool,
        typer.Option(
            "--no-stamp",
            help="Leave the stamp, for the install-template skill to write last.",
        ),
    ] = False,
) -> None:
    """Apply the mechanical part of a template upgrade.

    Rewrites only the template-owned files that check shows hold nothing of the
    repo's own (an earlier release's copy, or pins behind the template), leaves
    the rest and says why, and stamps this release once nothing is left (unless
    --no-stamp). Exits 0 when the repo ends current (but for a stamp held back),
    1 when files were left for the install-template skill, 2 on a usage error or
    a refusal.
    """
    _require_dir(repo)
    installed = paths.version()
    plan = plan_upgrade(
        repo, paths.template_root(), load_manifest(), installed, stamp=not no_stamp
    )
    _hold_prerelease(plan, installed, verb="apply", allowed=prerelease, dry_run=dry_run)
    if plan.refused is None and not dry_run and not allow_dirty:
        if changed := dirty(Path(plan.repo), list(plan.contents)):
            plan.refused = (
                f"uncommitted changes in {', '.join(changed)}; commit them first, "
                "or pass --allow-dirty"
            )
    if plan.refused is None and not dry_run:
        apply(plan)
    _print_plan(plan, as_json=as_json, dry_run=dry_run)
    if not plan.complete:
        raise typer.Exit(1)


@app.command()
def stamp(
    repo: Annotated[Path, typer.Argument(help="Repo to stamp (default: .).")] = Path(
        "."
    ),
    dry_run: Annotated[
        bool, typer.Option(help="Print what would change, and write nothing.")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    force: Annotated[
        bool,
        typer.Option(help="Stamp even though check reports files behind."),
    ] = False,
    prerelease: Annotated[
        bool,
        typer.Option(help="Stamp this release even though it is a prerelease."),
    ] = False,
) -> None:
    """Write the template stamp, the last step after ``upgrade --no-stamp``.

    Sets ``version`` in ``[tool.repotemplates]`` to this release, keeping
    ``omit`` and ``keep`` and writing the template's comment line, and renames
    a ``[tool.proj-template]`` table. A ``keep`` entry whose file is now the
    template's copy is dropped, when ``keep`` is a one-line inline table.
    Refuses while check still reports anything but the stamp behind (pass
    --force to stamp anyway). Exits 0 when stamped or already stamped, 2 on a
    usage error or a refusal.
    """
    _require_dir(repo)
    installed = paths.version()
    plan = plan_stamp(
        repo, paths.template_root(), load_manifest(), installed, force=force
    )
    _hold_prerelease(plan, installed, verb="stamp", allowed=prerelease, dry_run=dry_run)
    if plan.refused is None and not dry_run:
        apply(plan)
    _print_plan(plan, as_json=as_json, dry_run=dry_run)


class Shipped(StrEnum):
    template = "template"
    scripts = "scripts"


@app.command()
def path(
    what: Annotated[Shipped, typer.Argument(help="Which shipped directory.")],
) -> None:
    """Print the directory of the template or scripts this release ships.

    A skill body reads the template from here rather than from a checkout, so
    it applies the release that is installed.
    """
    root = paths.template_root() if what is Shipped.template else paths.scripts_root()
    typer.echo(str(root))


class Deps(StrEnum):
    dependabot = "dependabot"
    renovate = "renovate"


@app.command()
def init(
    dest: Annotated[
        Path,
        typer.Argument(
            help="Directory to create. Its basename becomes the project name.",
            show_default=False,
        ),
    ],
    license_key: Annotated[
        str, typer.Option("--license", help="License key, e.g. mit or apache-2.0.")
    ] = "mit",
    deps: Annotated[
        Deps | None,
        typer.Option(help="Dependency-update automation (asks on a terminal)."),
    ] = None,
) -> None:
    """Scaffold a new repo from the template this release ships.

    Runs the release's own init.sh on its own template/, so the new repo is
    stamped with this release. The curl-to-bash path in the README runs the same
    script from GitHub.
    """
    template = paths.template_root()
    if stray := paths.stray_files(template):
        raise typer.BadParameter(
            f"the checkout's template/ holds files git does not track "
            f"({', '.join(stray)}); remove them first, since init would copy them"
        )
    script = paths.scripts_root() / "init.sh"
    argv = [
        "bash",
        str(script),
        "--license",
        license_key,
        "--template-dir",
        str(template),
        "--template-version",
        paths.version(),
    ]
    if deps is not None:
        argv += ["--deps", deps.value]
    code = subprocess.run([*argv, str(dest)]).returncode
    if code != 0:
        raise typer.Exit(code)


@app.command()
def version() -> None:
    """Print the installed release."""
    typer.echo(paths.version())


symlink_app = typer.Typer(
    help="Make and check a repo's symlinks into cloud-synced folders.",
    no_args_is_help=True,
)
app.add_typer(symlink_app, name="symlink")


def _symlink_root(repo: Path | None) -> Path:
    target = repo or Path(".")
    _require_dir(target)
    return repo_root(target)


def _symlink_exit(reports: list[CheckoutReport]) -> None:
    if any(r.problems for r in reports):
        raise typer.Exit(2)
    if not all(r.ok for r in reports):
        raise typer.Exit(1)


def _ask(question: str) -> str:
    # On stderr, so --json output on stdout stays clean
    return str(typer.prompt(question, default="", show_default=False, err=True))


def _given(values: list[str], machine: Machine) -> dict[str, Path]:
    given: dict[str, Path] = {}
    for value in values:
        path, sep, folder = value.partition("=")
        target = expand(folder, machine) if sep else None
        if not path or target is None:
            raise typer.BadParameter(
                f"{value}: give the symlink's path and an absolute folder, joined by ="
            )
        if not is_dir(target):
            raise typer.BadParameter(f"{value}: {target} is not a folder")
        given[str(PurePosixPath(path))] = target
    return given


@symlink_app.command("check")
def symlink_check(
    repo: Annotated[
        Path | None, typer.Argument(help="Repo to check (default: .).")
    ] = None,
    worktrees: Annotated[
        bool, typer.Option(help="Check every checkout of the repo, each on its own.")
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option(
            "--json", help="Print JSON: an object, or an array with --worktrees."
        ),
    ] = False,
) -> None:
    """Report each symlink the repo's .symlinks.toml records (read-only).

    For each symlink: ok (a symlink whose target holds something and every expect
    path), missing, mount-down, target-missing, tilde (a ~ never expanded),
    not-a-directory, empty, expect-failed, or what is in the way
    (real-directory, file, parent-link); and whether git ignores the path.
    Exits 0 when every required symlink is ok, 1 when one is not, 2 on a usage
    error or a record that cannot be used.
    """
    root = _symlink_root(repo)
    reports = check_worktrees(root) if worktrees else [check_checkout(root)]
    if as_json:
        out = [r.to_dict() for r in reports] if worktrees else reports[0].to_dict()
        typer.echo(json.dumps(out, indent=2))
    else:
        typer.echo(render_checkouts(reports))
    _symlink_exit(reports)


@symlink_app.command("create")
def symlink_create(
    repo: Annotated[
        Path | None, typer.Argument(help="Repo to make symlinks in (default: .).")
    ] = None,
    repoint: Annotated[
        bool,
        typer.Option(help="Replace a symlink that points somewhere else."),
    ] = False,
    target: Annotated[
        list[str] | None,
        typer.Option(
            "--target",
            help="PATH=FOLDER: point the symlink recorded at PATH to FOLDER, and "
            "save its root to the setting. Repeatable.",
        ),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
) -> None:
    """Make each missing symlink the repo records, then check every symlink.

    A symlink's folder is found in another checkout's symlink, then the user's
    setting ($XDG_CONFIG_HOME/repotemplates/symlinks.toml), then the sync
    clients' usual folders, then by asking on a terminal, which saves the
    answer to the setting. More than one match is asked about, never guessed.
    Something in the way, or a path git does not ignore, stops that symlink:
    nothing is moved or deleted, and nothing is written inside a synced
    folder. Exits 0 when every required symlink ends ok, 1 when one does not, 2
    on a usage error or a record or setting that cannot be used.
    """
    root = _symlink_root(repo)
    machine = current_machine()
    given = _given(target or [], machine)
    try:
        report = create_symlinks(
            root,
            machine,
            ask=_ask if machine.interactive else None,
            repoint=repoint,
            given=given,
        )
    except SettingError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from exc
    if as_json:
        typer.echo(json.dumps(report.to_dict(), indent=2))
    else:
        typer.echo(render_checkout(report, create=True))
    _symlink_exit([report])


register(app, HOST)


def main() -> None:
    app(prog_name="repotemplates")
