"""The pkgskills host: the skills repotemplates ships, and how they are invoked.

``repotemplates skill <name>`` prints a body from the installed release, and
``repotemplates install`` writes a version-stamped stub where Claude Code and
Codex read skills. Three skills act on other repos (upgrading one, enrolling one
in Renovate, checking whether one publishes), so the default install is global.
``setup-symlinks`` acts on the repo it is run in, making that repo's symlinks
into synced folders, so a repo that records them carries its stub alone:
``repotemplates install setup-symlinks --local``. An install with no name writes
every skill's stub. A local stub calls ``uv run repotemplates``, so a repo that
carries one declares repotemplates in its dev group; a repo with no project
file carries no stub and names the ``uvx`` command in its README.
``test-init`` is not here: it tests a repotemplates checkout, so it stays in the
checkout's ``.claude/skills/``.
"""

from __future__ import annotations

from pkgskills import Host, Skill

__all__ = ["HOST"]

HOST = Host(
    dist="repotemplates",
    cli="repotemplates",
    prompts="repotemplates.prompts",
    artifacts=(
        Skill(name="install-template", sources=("install-template/SKILL.md",)),
        Skill(name="install-renovatabot", sources=("install-renovatabot/SKILL.md",)),
        Skill(name="check-publishing", sources=("check-publishing/SKILL.md",)),
        Skill(name="setup-symlinks", sources=("setup-symlinks/SKILL.md",)),
    ),
    render_cli=True,
    modes=("global", "local"),
)
