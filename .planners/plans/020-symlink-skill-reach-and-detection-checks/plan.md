---
id: 20
slug: symlink-skill-reach-and-detection-checks
status: active
branch: feature/020-symlink-skill-reach-and-detection-checks
created: 2026-12-07T14:08:00-08:00
concluded:
pr:
---

# Ship the setup-symlinks skill to any repo and check symlink detection on real machines

## Plan

### Goal

Plan 019 added `repotemplates symlink check` and `symlink create`, the `.symlinks.toml`
record, and the `setup-symlinks` skill. It closed with items it could not settle on one
machine. This plan takes them, so none is left without an owner.

### Inherited from plan 019

To build or decide:

1. **The skill does not reach every repo the command does.** A stub written by
   `install --local` calls the package through the repo's own environment
   (`uv run repotemplates`), so the skill works only where the package is a dependency
   of the repo. The command alone runs anywhere through `uvx`. Decide the route for a
   repo that is not a Python project or does not depend on the package: a stub that
   calls `uvx`, or the README line alone with no skill
2. **`install --local` writes every bundled skill's stub**, not one. A repo that wants
   only `setup-symlinks` gets the three that act on other repos as well. Decide whether
   the install takes a skill name
3. **Whether `repotemplates check` reports symlink state** for a repo that has a
   record (plan 019's open question 5). Not built; `check` is unchanged

To check, since plan 019 could only try them with stand-in directories:

4. Detection on macOS: the client's folders under `~/Library/CloudStorage` and the
   older `~/Google Drive`
5. Dropbox's own config as the way to find its folder, on macOS and Linux. Under WSL it
   was tried once on a real install and found the folder
6. A real dropped mount under WSL: which error it gives, and whether the command
   reports `mount-down` and not `target-missing`
   - Added 2026-12-07, from the owner: this is a WSL check only. A dropped mount has
     never been recorded on macOS, so `mount-down` there is not a case to chase. macOS
     has quirks of its own, and the known one is a read of an online-only file that
     stalls. So item 4 also looks at whether the command's own reads of a target (the
     listing behind the empty check, and each `expect` path) can stall there. Both
     only list or stat, and should not fetch a file's content
7. The `drive-folder` kind against a real shared folder, from the owner's account and
   from a second one, and then whether to detect a shortcut's target by the folder's id
8. The prompt in a real terminal: two matches, a choice, and the answer saved to the
   user's setting

Added 2026-12-07, from plan 019's review gate. Each changes a check, so none was fixed
at the close:

9. Outside a Drive mount, any empty directory above a missing target reads as
   `mount-down`
10. A real folder whose name starts with `~` reads as an unexpanded `~`, and no route
    can link it
11. A permission error at a symlink's path ends in a traceback. Not reproduced
12. A `git` failure other than "not a repository" reads as `no git`, which skips the
    ignore guard. Not reproduced

Items 9 and 10 were fixed on `dev` on 2026-12-07, each with tests, and are closed here.
For 9, an empty folder counts as a dropped mount only where a mount belongs: directly
under `/mnt`, `/media`, or `/Volumes`, or under a user's folder in `/media` or
`/run/media`. Any other empty folder above a missing target is `target-missing`. That
list of places is a judgement, and item 6 checks it against a real dropped mount. For
10, only a leading `~` in a symlink's stored target counts as unexpanded.

### Known from plan 019's run on one WSL machine

A machine with two Drive accounts mounted, both members of one shared drive, gets two
matches from detection. The command lists both and asks, and the answer is saved, so
it is asked once per drive per machine. Item 8 is the check of that path by hand.

### Order

Items 4 to 8 first, since a failed check changes what is built. Then 1 and 2 together,
since both are about how the skill is installed. Item 3 last, and only if wanted.

### Out of scope

- Adopting the command in any repo
- Native Windows

## Log

- **2026-12-07T19:05:21-08:00** — Item 2 is settled upstream, and item 1 stays here.
  - The install command is the one pkgskills mounts, so a skill name on it is a pkgskills change. Its plan 017 (install-by-name), a draft, holds it: install with no name writes every stub as it does now, and install with a name writes that one. The check takes a name the same way
  - Nothing is declared here for it. This repo gets the capability by raising its floor on pkgskills once that ships
  - The same plan stops a global install from deleting a local skill stub. Today a global install run inside a repo removes every local copy this host generated there, which would delete a setup-symlinks stub the repo carries on purpose
  - Item 1, how a local stub calls the CLI, is this repo's: the host's local prefix defaults to uv run, and the host here does not set it. The prefix is one value for every local stub the host writes
- **2026-12-07T21:52:50-08:00** — Activated.
  - Branch: `feature/020-symlink-skill-reach-and-detection-checks`
  - Base: `dev` at `e38250f`
  - Worktree: `.worktrees/020-symlink-skill-reach-and-detection-checks`
  - PR: pending
