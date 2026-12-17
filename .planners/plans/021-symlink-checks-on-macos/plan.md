---
id: 21
slug: symlink-checks-on-macos
status: active
branch: feature/021-symlink-checks-on-macos
created: 2026-12-07T21:57:55-08:00
concluded:
pr:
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
