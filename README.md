# repotemplates

Python project template with uv, ruff, pyrefly, pytest, pre-commit, GitHub Actions CI, and stanza release automation.

## Prerequisites

The scaffold script needs these on your `PATH`, and stops before creating
anything if one is missing:

- [uv](https://docs.astral.sh/uv/) — installs Python and the project's dependencies
- [gh](https://cli.github.com/), authenticated (`gh auth login`) — fetches the license and your author name
- [stanza](https://github.com/gitronald/stanza) — creates the GitHub repo and drives releases
- `git` and `rsync`

[planners](https://github.com/gitronald/planners) is installed for you as a uv
tool if it is missing. Everything else a scaffolded project uses — ruff, pyrefly,
pytest, and pre-commit — comes from its own dev dependency group.

## Quick Start

Download and run the scaffold script to create a new project:

```bash
curl -s https://raw.githubusercontent.com/gitronald/repotemplates/main/scripts/init.sh | bash -s <path>
```

Or add an alias to your `.bashrc` or `.zshrc`:

```bash
alias repo-init='curl -s https://raw.githubusercontent.com/gitronald/repotemplates/main/scripts/init.sh | bash -s'
```

Then create a new project:

```bash
repo-init ~/repos/myproject
repo-init ~/repos/myproject --license apache-2.0
repo-init ~/repos/myproject --source ~/repos/repotemplates   # scaffold from a local checkout or fork
```

With the `repotemplates` tool installed ([below](#the-repotemplates-cli)),
`repotemplates init` runs the same script on the template that release ships,
with no clone:

```bash
repotemplates init ~/repos/myproject
repotemplates init ~/repos/myproject --license apache-2.0 --deps renovate
```

`--source` still clones, so it scaffolds the source's committed tree: unpushed
commits are picked up, uncommitted edits are not. Without `--branch`, a local
checkout is cloned at whatever branch it has checked out; the script prints the
commit it used.

The script targets bash 3.2+, so it runs on stock macOS as well as Linux.

## What it does

1. Copies the template (the curl script clones it; `repotemplates init` uses the copy its release ships) and replaces placeholders: `PROJECT__NAME` becomes your project name, and `MODULE__NAME` becomes its Python module name (dashes become underscores)
2. Keeps the dependency-update automation chosen with `--deps` (Dependabot by default, or Renovate) and removes the other's files
3. Stamps the template release it used into `[tool.repotemplates]` in the new repo's `pyproject.toml`, so you can later tell which template version a repo carries (see [Template version stamp](#template-version-stamp))
4. Fetches a LICENSE file from GitHub's API (default: MIT) and records its SPDX id in `pyproject.toml`
5. Initializes a git repo, installs dependencies with `uv sync --all-groups`, and registers the pre-commit and post-merge hooks
6. Makes the initial commit
7. Runs `stanza init`, which creates the GitHub repo, then creates and pushes a `dev` branch

## Template version stamp

Every scaffolded repo records the template release it came from:

```toml
[tool.repotemplates]
version = "0.9.0"   # whichever release scaffolded it, not a version to match
```

The version is read from the *cloned* template, so `--branch dev` records the
prerelease actually applied rather than whatever a local checkout happens to be
on. The `install-template` skill re-stamps it on upgrade — and deliberately does
not stamp a newer release when an upgrade only partly lands, since a stamp that
overstates would make the next upgrade skip the repo.

The table is inert to anyone installing your package: build backends translate
only `[project]`, so it never reaches the wheel or the PyPI metadata. It does
appear in the sdist, which carries `pyproject.toml` unconditionally.

A repo may carry the table under its earlier name, `[tool.proj-template]`, with
the same `version` key. `check` reads both, and `stamp` and `upgrade` rename
it. Tools that read the stamp should accept both, preferring
`[tool.repotemplates]`.

To audit drift across repos, use `repotemplates check` (below).

## The repotemplates CLI

```bash
uv tool install repotemplates   # or run it once: uvx repotemplates check
```

| Command | What it does |
|---|---|
| `repotemplates init <path>` | Scaffold a new repo from this release's template |
| `repotemplates check [repo]` | Compare a repo, or every clone under `--repos-dir`, with the template (read-only) |
| `repotemplates upgrade [repo]` | Apply the mechanical part of a template upgrade |
| `repotemplates stamp [repo]` | Write the template stamp, the last step of an upgrade |
| `repotemplates symlink check [repo]` | Report a repo's symlinks into cloud-synced folders (read-only) |
| `repotemplates symlink create [repo]` | Make a repo's missing symlinks into cloud-synced folders, then check them |
| `repotemplates skill [name]` | Print a bundled skill's instructions |
| `repotemplates install` | Write the skill stubs Claude Code and Codex read |
| `repotemplates uninstall` | Remove the skill stubs it wrote, all or by name |
| `repotemplates path template\|scripts` | Print the directory of the template or scripts this release ships |
| `repotemplates version` | Print the installed release |

The tool carries the template and a manifest of every release's files, so it
needs no clone and no network.

## Checking a repo against the template

`repotemplates check` compares a repo with the template. It is read-only:
it never edits a repo (`repotemplates upgrade`, below, is the command that writes).

```bash
repotemplates check                      # the repo in the current directory
repotemplates check path/to/repo --json  # one JSON object, for scripts
repotemplates check --repos-dir ~/repos  # every stamped clone, as one table
```

For each repo it reports:

- **The stamp**: `latest`, `behind` or `ahead` of the newest release the tool
  knows, `alpha` (a prerelease), `unknown` (not a release number), `unreadable`,
  or `missing`. Both `[tool.repotemplates]` and `[tool.proj-template]` are
  read. A table with no `version` yet (written to hold `omit` or `keep` before
  the first stamp) reads `missing`, and its lists still count.
- **Each template-owned file**: `current` (matches the template this release
  ships), `matches vX.Y.Z` (an earlier release), `one-off` (matches no release),
  `kept vX.Y.Z` or `kept-behind vX.Y.Z` (a customization the repo keeps, below),
  `missing`, `local` (ignored and absent from both checkouts, below),
  `omitted` (left out by design, below), `retired` (a file the template no
  longer ships, still present), or `unreadable`. Each class has its own rule:
  - Claude hook scripts (`.claude/hooks/*.sh`), `.github/dependabot.yml`, and
    `.github/renovate.json`: exact content.
  - The `hooks` block of `.claude/settings.json`: normalized JSON, other keys
    ignored.
  - Pinned files (`.pre-commit-config.yaml` and the `test`, `publish`, and
    `renovate` workflows): compared with `rev:` values, action refs and their
    version comments, and the `python-version` matrix list masked. The pins get
    their own verdict: `same`, `ahead`, `behind`, `mixed`, or `differs`. A pin
    newer than the template's is `ahead`, which is not drift.
  - `.gitignore` and `.gitattributes`: every template rule must hold, which git
    answers for a probe path (`git check-ignore`, `git check-attr`), so spelling
    and local additions do not count. A rule is `partial` when it does not hold,
    and waived when the repo tracks a path the rule would ignore (a repo that
    tracks `.claude/settings.json` leaves out `.claude/` on purpose).
- **Files left out by design**: a repo on Dependabot has no Renovate files, and
  the reverse, so those read `omitted`. Any other file the repo leaves out on
  purpose is listed in the stamp table, which `check` cannot otherwise tell from
  a file lost by accident:

  ```toml
  [tool.repotemplates]
  version = "0.13.0"
  omit = [".github/workflows/publish.yml"]   # this repo does not publish
  ```
- **Files kept in the repo's own form**: a template file the repo customizes on
  purpose (a Stop hook with an extra step, a workflow with an added job) is
  recorded in the stamp table's `keep`, with the release it was last reviewed
  against. Such a file that matches no release reads `kept` while the
  template's copy is unchanged since that release, and counts as current. Once
  a later release changes the template's copy (pins aside), it reads
  `kept-behind` and is drift again until someone reviews the change and moves
  the release forward. Pins in a kept file are still compared. An entry whose
  file has come to equal a release's copy no longer records a difference, and
  the next stamp write drops it.

  ```toml
  [tool.repotemplates]
  version = "0.15.0"
  keep = {".github/workflows/test.yml" = "0.15.0"}   # adds a docs job
  ```
- **Files a worktree ignores**: in a linked worktree (`git worktree add`), a
  template file the repo gitignores, such as `.claude/` in the template's own
  `.gitignore`, is not checked out. `check` reads it from the main worktree
  instead, and its row names where it was read; `upgrade` leaves it for that
  checkout.
- **Ignored files absent from both checkouts**: a repo taking the template
  for the first time may have no copy in either checkout. Those files read
  `local`, in the main checkout too, unless declared `omitted`. The table and
  `--json` detail say "ignored; write it in each checkout after the merge".
  `stamp` accepts them without `--force`, while `check` keeps them noncurrent
  (exit 1) so the pending writes stay visible. The settings hook-entries row
  follows `.claude/settings.json`; an existing file without hooks stays
  `missing`. A stale copy in the main checkout still blocks stamping.
- **The ruff rev against the lock**: the `ruff-pre-commit` rev in
  `.pre-commit-config.yaml` always equals the ruff in `uv.lock`, since the
  commit hook runs the one and CI the other. The pair gets a row of its own:
  `same`, `differs` (drift, even when every pin is current), or `unlocked` (no
  ruff in `uv.lock`). The template's rev is a floor: a lock newer than it leads
  the rev, and a lock older than it moves up to it.
- **Git state of the Claude settings files**: tracked, ignored, untracked, or
  absent. An ignored file never reaches a fresh clone or a cloud session; the
  template ignores `.claude/` by default, so this is information, not drift.

It exits 0 when the stamp is the latest and every file is current, kept, or
omitted with no pin behind, 1 when anything differs or `--repos-dir` finds no
repo to check, and 2 on a usage error. `--markdown` prints Markdown tables.
With `--repos-dir`, `--json` prints an array, and `*-archive` repos and repos
with no stamp are skipped unless `--include-archived` or `--all` is given.

## Upgrading a repo

`repotemplates upgrade` applies the mechanical part of an upgrade, and writes
only what `check` shows holds nothing of the repo's own:

```bash
repotemplates upgrade path/to/repo --dry-run   # what it would write and skip
repotemplates upgrade path/to/repo
```

- A file that equals an earlier release's copy takes this release's. A pinned
  file keeps the repo's newer pins and its Python matrix list, and
  `.claude/settings.json` has only its `hooks` block replaced.
- A pinned file whose pins are behind the template's has them raised.
- A `local` file takes the template's copy in the checkout where `upgrade`
  runs. Ignored files do not travel with a merge; write them into each checkout
  after the merge even if the upgrade worktree had a temporary copy.
- The `ruff-pre-commit` rev moves to the locked ruff, or to the template's rev
  when the lock is older (within the repo's `ruff` range in `pyproject.toml`),
  and ruff is relocked to exactly that version with
  `uv lock --upgrade-package ruff==<version>`. When uv cannot run, the row names
  that command and the stamp waits.
- A file `keep` records is left as it is.
- Anything else (a customized file, a kept one whose template copy has changed,
  a missing one, an ignore file lacking rules, a file read from the main
  worktree) is left, with the reason, for the `install-template` skill.
- The stamp moves to this release only when every file then reads current or
  omitted, so it never overstates what the repo carries. `--no-stamp` leaves it
  alone, for an upgrade with more to do than the files `upgrade` tracks: the
  `install-template` skill passes it and writes the stamp once the rest lands.

It exits 0 when the repo ends current (but for a stamp `--no-stamp` held back)
and 1 when files were left. It refuses (exit 2) a repo stamped newer than the
tool, a tracked file with uncommitted changes (`--allow-dirty` overrides), and
a prerelease of the tool itself (`--prerelease` overrides), since that would
stamp a release that never shipped.

`repotemplates stamp` writes the stamp alone, the last step after
`upgrade --no-stamp`:

```bash
repotemplates stamp path/to/repo --dry-run
repotemplates stamp path/to/repo
```

It sets `version` in `[tool.repotemplates]` to this release, keeps `omit` and
`keep` (dropping a `keep` entry whose file is now the template's copy, when
`keep` is a one-line inline table), writes the template's comment line in
place of an earlier one (or above a table written by hand), and renames a
`[tool.proj-template]` table. It accepts `local` rows awaiting post-merge
writes. It otherwise refuses (exit 2) while `check` still reports anything but
the stamp behind, unless `--force`. Like `upgrade`, it also refuses a repo
stamped newer than the tool and a prerelease of the tool.

## Symlinks into synced folders

Some repos keep data out of git in a cloud-synced folder (a Google Drive shared
drive, a Drive folder shared with you, a Dropbox folder) and reach it through a
gitignored symlink. `repotemplates symlink` makes that symlink in each checkout, on
each machine, from a record the repo commits, so no README has to carry one
person's mount path:

```bash
uvx repotemplates symlink create   # make the missing symlinks, then check them
uvx repotemplates symlink check    # report them (read-only)
```

The record is all they need from a repo, so they work in any repo, scaffolded from the
template or not, Python or not. A repo with no record has nothing to link, and
the template does not ship one.

### The record

`.symlinks.toml` at the repo root, one `[[symlink]]` per symlink, naming each folder the
way its drive names it:

```toml
[[symlink]]
path = "data/external"             # where the symlink goes, relative to the repo root
kind = "shared-drive"              # shared-drive | drive-folder | dropbox
drive = "Example Team Drive"       # shared-drive: the drive's name
folder = "Data"                    # the path below the drive, folder, or Dropbox root
required = true                    # the default; false lets check pass without it
expect = ["README.md"]             # paths that must exist through the symlink
```

| Kind | Records |
|---|---|
| `shared-drive` | `drive`, the shared drive's name, and `folder` below it (empty for the drive itself) |
| `drive-folder` | `id` and `name`, a Drive folder's id and name, and `folder` below it |
| `dropbox` | `folder`, the path below the Dropbox folder |

A record never holds an absolute path, a drive letter, or a home directory
(`~`, `$HOME`, `%USERPROFILE%`): the command refuses one and names the field.
`expect` guards against a symlink that looks right and is not, since an empty or
mistaken target would make every later step pass on nothing.

The symlink's path must be gitignored, with a line such as `/data/external`:
anchored, and with no trailing slash, because git sees a symlink as a file and
`data/external/` does not match it. A record names a drive or folder, which a
public repo shows to everyone.

### Finding the folder

For each symlink, `create` takes the first of these that gives a folder that
exists:

1. **Another checkout of the repo.** In a worktree, the main checkout's symlink,
   whose target is reused
2. **Your setting**, `repotemplates/symlinks.toml` under `$XDG_CONFIG_HOME` (or
   `~/.config`, on every platform), which maps each drive or folder to where it
   is on this machine:

   ```toml
   [shared-drive]
   "Example Team Drive" = "/path/to/Shared drives/Example Team Drive"

   [drive-folder]
   "folder-id" = "/path/to/the/folder"

   [dropbox]
   root = "/path/to/Dropbox"

   [dropbox.folders]                # a recorded folder you keep somewhere else
   "Team/Data" = "/path/to/it"
   ```
3. **Detection** of the sync clients' usual folders: under WSL, each mounted
   Windows drive with `Shared drives` or `My Drive` at its root; on macOS,
   `~/Library/CloudStorage/GoogleDrive-*` and the older `~/Google Drive`; for
   Dropbox, the folders its own `info.json` names. A `drive-folder` symlink is
   detected where the client puts a folder someone else shared with you, once a
   shortcut to it is in your My Drive: `.shortcut-targets-by-id/<id>/<name>`
   under the mount, tried as a whole path, since under WSL the folders above
   the name cannot be listed (macOS lists them). So `name` has to be the
   folder's current name. A folder in
   your own My Drive has no such path, and resolves through another checkout,
   the setting, or asking
4. **Asking**, on a terminal, and saving the answer to the setting, so each
   machine is asked once and not once per checkout

More than one match (two accounts mounted, each with the drive) is listed and
asked about, never guessed. Without a terminal, a symlink that reaches step 4
is left `unresolved`, and the report names the command to run in a terminal.
`--target PATH=FOLDER` gives the folder for the symlink recorded at PATH
instead, and saves its root to the setting when it makes or repoints the
symlink. On Linux, which has no Drive
client, a Drive symlink resolves through the setting, another checkout, or
asking. Native Windows is not supported, since a symlink there needs a
privilege most accounts lack.

### What it reports

Each symlink gets a state:

| State | Meaning |
|---|---|
| `ok` | a symlink whose target holds something, and every `expect` path |
| `missing` | nothing at the path |
| `mount-down` | the target's mount is not there: a Drive mount with neither `Shared drives` nor `My Drive`, an empty mount point (a folder directly under `/mnt`, `/media`, or `/Volumes`, or under a user's folder in `/media` or `/run/media`), or a mount that answers with an error |
| `target-missing` | the mount answers, and the path under it does not exist; or the symlink loops back on itself |
| `tilde` | the symlink's target starts with a `~` that was never expanded |
| `not-a-directory`, `empty`, `expect-failed` | the target is a file, holds nothing, or lacks an `expect` path |
| `real-directory`, `file`, `parent-link` | something else is in the way: a directory, a file, or a symlink above the path |
| `unreadable` | the path cannot be read, as when a folder above it denies permission |

It also reports whether git ignores the path (`ignored`, `not ignored`,
`tracked`, `no git`, or `git failed`); a symlink counts as `ok` only when it is
ignored or there is no git. `git failed` is a repository git could not read (a
damaged `.git`, an owner git does not trust), which leaves the ignore check
unanswered, so it stops the symlink as `not ignored` does. An `unreadable`
path stops it too. `create` adds an action: `created`, `repointed`, `kept`,
`blocked`, `unresolved`, or `failed`.

`create` writes the symlinks, the directories they sit in, and your setting,
and nothing else. It never moves or deletes what is in the
way and never writes inside a synced folder; a path that git does not ignore
stops its symlink, with the ignore line to add. A symlink that points somewhere else
is left and reported, and replaced only with `--repoint`. `check --worktrees`
reports every checkout of the repo, each against its own record.

Both exit 0 when every required symlink is `ok`, 1 when one is not, and 2 on a
usage error or a record (or, for `create`, a setting) that cannot be used.
`--json` prints an object, or an array for `check --worktrees`. A repo's tests
or setup can call `symlink check` to name a missing symlink and the command that
makes it, in place of failing on a missing path.

## Skills

The package ships four Claude Code and Codex skills: `install-template`
(scaffold a repo, or upgrade one to the template), `install-renovatabot`
(enroll a repo in the self-hosted Renovate), `check-publishing` (establish
whether a scaffolded repo actually publishes to PyPI, since `publish.yml` is off
until `PUBLISH_ENABLED` is `true`), and `setup-symlinks` (make, check, or repair a
repo's symlinks into synced folders, and handle what needs a person: two matching
folders, something in the way, a folder that does not exist yet). Install them
once:

```bash
repotemplates install            # stubs under ~/.claude/skills and ~/.agents/skills
repotemplates install --check    # ok, or what is missing or drifted
repotemplates skill install-template   # print a skill's instructions
```

Each stub runs `repotemplates skill <name>`, so the instructions an agent reads
always come from the installed release, and so does the template they apply:
`repotemplates path template` prints the directory the release ships.
`install --local` writes the stubs into the enclosing repo instead, calling
`uv run repotemplates`.

The first three skills act on other repos, so a global install suits them.
`setup-symlinks` acts on the repo it is run in, so a repo that records symlinks
can carry that one stub, committed, for anyone who clones it:

```bash
uv add --dev repotemplates
uv run repotemplates install setup-symlinks --local
uv run repotemplates install setup-symlinks --local --check
```

An install or a check with no name covers every skill; with a name, only that
one. The stub checks and repairs itself by name, and a global install on the
same machine leaves it in place. A local stub calls `uv run repotemplates`,
which finds the command only in the repo's own environment, so the repo
declares `repotemplates` in its dev group; the install warns when it does
not. A repo that once ran `repotemplates install --local` holds all four
stubs, and `repotemplates uninstall install-template install-renovatabot
check-publishing --local --yes` removes the other three and leaves
`setup-symlinks` carried. A repo that is not a uv project
carries no stub: its README names `uvx repotemplates symlink create`, and the
command is complete without the skill.

## Developing repotemplates

Working on the template itself needs `uv`, `planners`, and, for the scaffold
suite, `git` and `rsync`. The root `pyproject.toml` is the `repotemplates` CLI
package (`src/repotemplates/`), and its dev group supplies `pre-commit`,
`shellcheck`, `pytest`, `ruff`, and `pyrefly`:

```bash
uv sync
uv run pre-commit install --hook-type pre-commit --hook-type post-merge
```

Run the checks after changing `scripts/` or `template/`. The behavioral test
scaffolds from the checkout's HEAD, so commit first:

```bash
/bin/bash tests/portability.test.sh
/bin/bash tests/init.test.sh
git ls-files -co --exclude-standard -- '*.sh' | xargs uv run shellcheck
```

Run the Python checks after changing the CLI:

```bash
uv run ruff check . && uv run ruff format --check .
uv run pyrefly check
uv run pytest
```

After each release, regenerate the release manifest on `dev` and commit it:
`uv run python scripts/build_manifest.py`. CI fails until it lists the new tag.

## Template structure

```
MODULE__NAME/
├── __init__.py
├── cli.py
├── py.typed
tests/
├── __init__.py
├── test_MODULE__NAME.py
.planners/
├── README.md                  # generated plans index (planners CLI)
├── plans/
.claude/
├── CLAUDE.md
├── settings.json              # shared hooks (Stop: lint + type-check gate)
├── hooks/
│   └── lint-typecheck.sh
.github/
├── dependabot.yml             # or the Renovate pair, per --deps
├── renovate.json
├── workflows/
│   ├── test.yml               # sets TERM=dumb, see below
│   ├── publish.yml            # off until PUBLISH_ENABLED is true
│   └── renovate.yml
CHANGELOG.md
README.md
pyproject.toml
.gitignore
.gitattributes                 # .planners/README.md merge=union (planners index)
.pre-commit-config.yaml
.python-version
```

The test workflow sets `TERM: dumb` for its job. typer styles `--help` and
usage errors whenever `GITHUB_ACTIONS` is set, inside `typer.testing.CliRunner`
too, and the style codes split option names, so an assertion such as
`"--name" in result.output` passes locally and fails in CI. A dumb terminal
gets plain text. To see a CI-only failure of this kind locally:

```bash
GITHUB_ACTIONS=true uv run pytest
```

The sample test reads `--help`, so a workflow that lost the line fails on its
first push.
