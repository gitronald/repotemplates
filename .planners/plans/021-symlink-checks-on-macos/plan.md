---
id: 21
slug: symlink-checks-on-macos
status: implemented
branch: feature/021-symlink-checks-on-macos
created: 2026-12-07T21:57:55-08:00
concluded:
pr: https://github.com/gitronald/repotemplates/pull/98
---

# Check symlink detection on macOS and a mount that drops in use

## Plan

### Goal

Plan 020 ran every check of `repotemplates symlink` that one WSL machine allows. What
is left needs a machine or a moment that plan did not have. This plan holds those
checks, so each has an owner.

### Inherited from plan 020

To check, on a macOS machine with the Drive and Dropbox clients installed:

1. Detection of Google Drive: the client's folders under `~/Library/CloudStorage`
   and the older `~/Google Drive` (plan 020 item 4)
2. Whether the command's own reads of a target can stall on an online-only file.
   The listing behind the empty check and each `expect` path only list or stat, and
   should not fetch a file's content (plan 020 item 4)
3. Dropbox's own config as the way to find its folder, on macOS and on Linux
   (plan 020 item 5)
4. A `drive-folder` symlink found at `.shortcut-targets-by-id/<id>/<name>` under the
   client's folder. Plan 020 built this from what a WSL mount shows, where the
   folders above the name refuse a listing and the whole path answers. Whether
   macOS lays it out the same way was not seen

To check, on any machine:

5. A mount that drops while a process is using it: which error it gives, and
   whether the command reports `mount-down`. Plan 020 checked only drive-letter
   folders with nothing mounted on them
6. A `drive-folder` symlink from the account that owns the folder, beside an
   account it is shared with. Plan 020 had two accounts that both reached a folder
   neither owned

### Order

Items 1 to 4 in one sitting on a macOS machine. Items 5 and 6 when the chance comes;
neither is worth forcing.

### Out of scope

- Native Windows
- Reporting symlink state from `repotemplates check`, which plan 020 decided against

## Log

- **2026-12-16T17:55:25-08:00** — Activated.
  - Branch: `feature/021-symlink-checks-on-macos`
  - Base: `dev` at `2329478`
  - Worktree: `.worktrees/021-symlink-checks-on-macos`
  - PR: pending
- **2026-12-16T17:57:24-08:00** — Items 1 to 4 run on a macOS machine with Google Drive for desktop signed in to one account, in scratch repositories with a scratch config folder, so no real setting or symlink was touched.
      - Item 1: detection found the client's folder, `Library/CloudStorage/GoogleDrive-<account>` in the home folder, with both markers. A `Google Drive` in the home folder is also on this machine, as a symlink to that same folder, not the older client's own folder: detection returned both roots, and the two candidates for a shared drive collapsed to one by their real path, so `create` linked it with no question. The older layout, a real `Google Drive` folder, was not on this machine and was not seen
      - Item 2: the client keeps not-downloaded files as `dataless` (the file flag `ls -lO` shows). A `drive-folder` symlink whose `expect` named a dataless file ran `create` in 0.26 s and `check` in 0.21 s, both `ok`, and the file was still dataless afterwards: the stat and the listing fetched no content. No dataless folder was found to list, and the client was not taken offline, so a read against a client that does not answer was not seen
      - Item 3: not run on a real install. This machine has no Dropbox client and no `.dropbox/info.json` in the home folder; detection returned no root, and a `dropbox` symlink without a terminal ended `unresolved`, naming the command and the `--target` route. No Linux machine was at hand. Both stay open beside items 5 and 6
      - Item 4: the layout is the same as under WSL: `.shortcut-targets-by-id/<id>/<name>` under the client's folder, and a shared folder was detected and linked by its whole path. One difference: macOS lists the id folders and the folder above them, where WSL refuses. A renamed folder could be found by its id here but not under WSL, so detection still tries the whole path on every platform. A record with the right id and an old name ends `unresolved`, as before
      - Docs: the README and the resolver's comment now say the listing is refused under WSL, not everywhere
- **2026-12-16T17:58:24-08:00** — pyrefly on macOS reported `release` in `_is_wsl` as possibly unbound (on dev as well; Linux CI is clean, since the platform check reads differently there). The failed read now sets an empty release, with the same result, and pyrefly is clean on macOS.
- **2026-12-16T17:59:00-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/98
- **2026-12-16T17:59:06-08:00** — Implemented: 3 commits ahead of `dev`.
