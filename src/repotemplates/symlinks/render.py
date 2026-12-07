"""Plain-text reports for ``symlink check`` and ``symlink create``."""

from __future__ import annotations

import shlex
from collections.abc import Sequence

from repotemplates.symlinks.record import RECORD
from repotemplates.symlinks.run import CheckoutReport

__all__ = ["render_checkout", "render_checkouts"]


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(r[i]) for r in [headers, *rows]) for i in range(len(headers))]
    return "\n".join(
        "  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip()
        for row in [headers, *rows]
    )


def render_checkout(report: CheckoutReport, *, create: bool = False) -> str:
    head = [f"repo: {report.name} ({report.path})"]
    if report.problems:
        lines = [f"{RECORD} cannot be used:", *(f"  {p}" for p in report.problems)]
        return "\n".join([*head, *lines])
    if not report.record:
        return "\n".join([*head, f"nothing to link: no {RECORD}"])
    if not report.symlinks:
        return "\n".join([*head, f"nothing to link: {RECORD} lists no symlinks"])
    headers = ["symlink", "state", *(["action"] if create else []), "git", "target"]
    headers.append("detail")
    rows = [
        [
            lnk.path + ("" if lnk.required else " (optional)"),
            lnk.state,
            *([lnk.action or "-"] if create else []),
            lnk.git,
            lnk.target or "-",
            "; ".join(lnk.detail),
        ]
        for lnk in report.symlinks
    ]
    tail = [f"note: {note}" for note in report.notes]
    if not create and any(lnk.state == "missing" for lnk in report.symlinks):
        command = f"repotemplates symlink create {shlex.quote(report.path)}"
        tail.append(f"make the missing symlinks with: {command}")
    return "\n".join([*head, "", _table(headers, rows), *tail])


def render_checkouts(reports: Sequence[CheckoutReport]) -> str:
    return "\n\n".join(render_checkout(r) for r in reports)
