---
name: setup-symlinks
description: Make, check, or repair a repo's gitignored links into cloud-synced folders (a Google Drive shared drive or shared folder, Dropbox) from its committed `.links.toml`. Use in a repo that has one, when a clone, worktree, or machine lacks a data link, when a path through one is missing, or to add a record.
---

# Set up links

A repo that keeps data in a cloud-synced folder commits `.links.toml`, which names each
folder the way its drive names it, and reaches the folder through a gitignored symlink.
`{cli} links create` finds the folder on this machine and makes the links;
`{cli} links check` reports them. This skill runs those commands and handles what needs a
person. The commands are complete without it: anything they can settle, leave to them.

## Rules

- Never move, delete, or rename what is at a link's path, and never create, move, or
  delete anything inside a synced folder: every write there is an upload others see
- Never choose between two matching folders, and never search the disk or the mounts for
  a folder yourself. Ask the person
- Never make a link with `ln -s`, and never edit the user's setting file by hand:
  `--target` (below) writes it, and the command checks what it makes
- Repoint an existing link (`--repoint`) only once the person agrees its target is wrong

## Check

```bash
{cli} links check --worktrees
```

It is read-only. Run it in the repo, or name the repo as an argument. `--worktrees`
covers every checkout; a new worktree lacking its link is the commonest case. It exits 0
when every required link is `ok`, 1 when one is not, and 2 when the record cannot be
used (the message names the field). Add `--json` to read the fields.

What each state means, and what to do:

| State | Meaning | Do |
|---|---|---|
| `ok` | the target holds something, and every `expect` path | nothing |
| `missing` | no link yet | `{cli} links create` |
| `mount-down` | the drive is not mounted: the sync client is stopped, signed out, or dropped the mount | ask the person to start or restart the client, then check again. Do not repoint |
| `target-missing` | the mount answers, and the folder is not under it: renamed, moved, or not shared with this person | ask; repoint once they name the right folder |
| `tilde` | a hand-made link with a `~` that was never expanded | `{cli} links create --repoint` |
| `empty`, `expect-failed` | the folder exists and lacks what the record expects: the wrong folder, or not synced yet | ask before repointing |
| `not-a-directory` | the link points to a file | ask |
| `real-directory`, `file` | something else is at the path | stop, and ask the person what it is (a local copy?). They move it aside; then run create |
| `parent-link` | a directory above the link is itself a link | ask |

The `git` column must read `ignored` (or `no git`). `not ignored` names the line to add to
`.gitignore`, such as `/data/external`, anchored and with no trailing slash: git sees a
symlink as a file, so `data/external/` does not match it. `tracked` means a link was
committed; the detail names the `git rm --cached` command. Make either change only with
the person's agreement, since it changes the repo.

## Create

```bash
{cli} links create
```

It looks for each folder in another checkout's link (in a worktree, the main checkout's),
then the user's setting, then the sync clients' usual folders, and makes what is missing.
It then runs the checks and prints the same table with an `action` column: `created`,
`repointed`, `kept`, `blocked` (something in the way, or a path git does not ignore),
`unresolved`, or `failed`.

A session has no terminal, so the command cannot ask, and an `unresolved` row says why:

- **More than one folder matches** (two accounts mounted, each with the drive): show the
  person the listed folders and ask which. Then pass their choice with `--target`
- **Not found**: ask the person where the drive or folder is on this machine. Then pass
  it with `--target`
- **The folder does not exist yet**: it has not been made on the drive, or not shared
  with this person. Do not create it. Say so; once the owner makes or shares it, run
  create again

`--target LINK=FOLDER` links the recorded path LINK to FOLDER, the folder the link points
to (an absolute path), and saves the root above it to the user's setting, so the next
checkout on this machine needs no answer. It is repeatable, one per link:

```bash
{cli} links create --target "data/external=/path/the/person/gave"
```

`{cli} links create --repoint` replaces a link that points somewhere else; without it,
such a link is left and the detail names where the command would point it.

## Adding a record

When the person asks to set links up in a repo that has none, write `.links.toml` at the
root, one `[[link]]` per link:

```toml
[[link]]
path = "data/external"             # where the link goes, relative to the repo root
kind = "shared-drive"              # shared-drive | drive-folder | dropbox
drive = "Example Team Drive"       # shared-drive: the drive's name
folder = "Data"                    # the path below the drive, folder, or Dropbox root
required = true                    # the default; false lets check pass without it
expect = ["README.md"]             # paths that must exist through the link
```

A `drive-folder` link records the folder's Drive `id` and `name` in place of `drive`; a
`dropbox` link records only `folder`, the path below the Dropbox folder. The record never
holds an absolute path, a drive letter, or a home directory, and the command refuses one.
Also add the ignore line (`/data/external`), and a line in the README naming
`uvx repotemplates links create`. The record names a drive or folder, which a public
repo shows to everyone: say so before it is committed.
