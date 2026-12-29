---
id: 24
slug: symlink-add-command
status: draft
branch:
created: 2026-12-16T13:19:40-08:00
concluded:
pr:
---

# Add a symlink add command that writes a record from a local folder

## Plan

### Goal

`repotemplates symlink create` and `check` start from a `.symlinks.toml` that already
exists. Writing that record is done by hand today, following the setup-symlinks skill:
find the folder's kind and names, find a Drive folder's ID, write the TOML, add the
anchored ignore line, add a README line, then run `create`. The ID is the hard step: the
mount shows a folder's path, never its ID, and a Drive API client may be signed in to a
different account than the mount.

`repotemplates symlink add <path> <folder>` does all of it from the folder as this
machine reaches it:

```bash
repotemplates symlink add data/external "$DRIVE/My Drive/Projects/example/data"
```

### Decisions

1. **The kind comes from where the folder sits.** Under a root that
   `google_roots` or `dropbox_roots` returns:
   - `Shared drives/<drive>/<folder>` gives `shared-drive`, with `drive` and `folder`
   - `.shortcut-targets-by-id/<id>/<name>/<folder>` gives `drive-folder`, with the
     `id` and `name` read from the path
   - `My Drive/.../<name>/<folder>` gives `drive-folder` for a folder in the
     account's own My Drive. Its ID needs a lookup (decision 2)
   - below the Dropbox folder gives `dropbox`, with `folder`

   A path under none of these is refused with the roots that were tried. The command
   never guesses a kind.
2. **A My Drive folder's ID comes from the Drive client's local metadata.** Drive for
   desktop keeps a SQLite database per signed-in account (`metadata_sqlite_db`, in the
   client's data folder: `Google\DriveFS\<account>` under the Windows local app data
   folder, `Library/Application Support/Google/DriveFS/<account>` under a macOS home).
   Its `items` table holds each item's cloud `id`, `local_title`, and `is_folder`, and
   `stable_parents` links each item to its parent. The command:
   - reads a copy, read-only, since the client holds the file open
   - walks from each account's My Drive root down the path's names, and keeps the
     accounts where the whole path matches
   - uses the ID when exactly one distinct ID matches; with none, or two that differ,
     it stops and asks for `--id`
   - names in its output where the ID came from (the account folder), so the person
     can confirm it

   This format is not a public interface and can change with a client release. A read
   that fails or finds no `items` table falls back to `--id`, and tests use a fixture
   database, never the real client's.
3. **`--id` and `--name` override the lookup.** `--id` is required when the lookup
   cannot run (Linux, a missing client, an unknown format). `--kind` forces a kind only
   to settle an ambiguous path, and is checked against the path like the rest.
4. **The record is appended, never rewritten.** `add` validates the new entry with
   `parse_record`, including its overlap check against the entries already there, and
   appends one `[[symlink]]` block with a one-line comment naming the folder. A path
   already recorded is refused, with the existing entry shown. The record holds no
   absolute path, drive letter, or home folder, as `parse_record` already enforces.
5. **The ignore line is added unless git already ignores the path.** It uses
   `ignore_line`, so the anchoring and escaping match what `check` asks for. A repo with
   no `.gitignore` gets one. Outside git, no line is written and the output says so.
6. **The symlink is made through the same path as `create --target`.** The folder given
   is the target, and its root is saved to the user's setting, so the next checkout on
   the machine needs no answer. The command ends by printing the same table `create`
   prints.
7. **`expect` is offered, not inferred.** `--expect <path>` (repeatable) records paths
   that must exist through the symlink. Without it the record has none; an empty folder
   then checks as `empty` until something is put in it, and the output says so.
8. **The README line is printed, not written.** READMEs differ too much for a safe edit.
   The command prints the line the skill asks for (`uvx repotemplates symlink create`)
   when the README does not already name the command.
9. **The skill points to `add`.** The "Adding a record" section of setup-symlinks becomes
   a short call to `add`, keeping the hand-written record as the fallback when `add`
   refuses.

### Order

1. Kind detection from a path (decision 1), with tests per kind and per refusal
2. The metadata lookup (decision 2) against a fixture database: one account, two
   accounts with the same ID, two with different IDs, a missing table, a locked file
3. Appending to the record and the ignore line (decisions 4, 5)
4. The command, wiring the steps to `create --target` (decisions 3, 6, 7, 8)
5. The skill text (decision 9)
6. A check on a WSL machine with Drive for desktop: a folder in the account's own My
   Drive, one shared through a shortcut, and one in a shared drive

### Risks

- The metadata format changes. The fallback to `--id` keeps `add` usable, and the
  output always says when the lookup was skipped
- Two signed-in accounts reach the same folder through different roots. Decision 2 keeps
  the ID only when it is the same; the target is still the path the person gave

### Out of scope

- Creating a folder in a synced drive. `add` links to a folder that exists
- Calling the Drive API. The lookup stays local
- Removing or renaming a record entry
