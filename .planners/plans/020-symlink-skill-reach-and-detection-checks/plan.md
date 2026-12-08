---
id: 20
slug: symlink-skill-reach-and-detection-checks
status: done
branch: feature/020-symlink-skill-reach-and-detection-checks
created: 2026-12-07T14:08:00-08:00
concluded: 2026-12-07T21:59:55-08:00
pr: https://github.com/gitronald/repotemplates/pull/83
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
- **2026-12-07T21:55:55-08:00** — Items 6, 7, 8, 11, and 12 run on a WSL machine with two Drive accounts mounted, in scratch repositories with a scratch config folder, so no real setting or symlink was touched.
    - Item 6: not a mount dropped while in use, which could not be made without stopping the client. The machine has two drive-letter folders under the mount directory with nothing mounted on them, which is what a drive that is gone leaves. A symlink into each reads `mount-down`: by the missing Drive markers when the target names one, and as an empty mount point otherwise. The error a mount gives when it drops under a running process is still not recorded
    - Item 7: a folder shared from another account is reached at `.shortcut-targets-by-id/<id>/<name>` under each mount. That folder and the id folder below it refuse a listing (permission denied), and the whole path answers, so detection tries the whole path and cannot find a renamed folder by id alone. Built: `create` detects it, and with both accounts reaching the folder it lists two matches. The owner's side was not run: neither account on this machine owns a folder the other reaches. A folder in its owner's own My Drive has no id on the filesystem, so it stays with a checkout, the setting, or asking
    - Item 8: run under a pseudo-terminal, not typed by a person. Two matches were listed, a number chosen, the symlink made, and the drive's folder saved to the setting. A second scratch repository then resolved from the setting with no question
    - Item 11: reproduced. A folder above the symlink's path with no permissions ended both commands in a traceback from the first `lstat`. Now the state `unreadable`, which blocks `create`
    - Item 12: reproduced with a `.git` file that is not a gitfile. git exits 128, the checkout read as `no git`, and the ignore guard was skipped. Now `git failed`, which blocks `create`; only "not a git repository" and a machine without git read `no git`
    - Items 4 and 5 need a macOS machine and were not run
    - Suite: 312 passed; ruff and pyrefly clean
- **2026-12-07T21:56:01-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/83
- **2026-12-07T21:56:54-08:00** — Items 1 to 3 settled, after pkgskills 0.7.0 shipped named installs.
    - Item 2: the floor on pkgskills is now 0.7.0, and nothing else was needed. `install --local setup-symlinks` in a scratch repository wrote that one skill's two stubs. The named check passed and the check with no name failed on the three skills left out, with a note naming the named check. A global install run in the same repository left the carried stub as it was
    - Item 1: a local stub keeps calling `uv run`, and a repo that carries the stub declares this package in its dev group. Not a `uvx` prefix: upstream reproduced the failure (a stub in a repo that does not require the host cannot spawn the command) and its owner settled that the answer is the dependency, with a warning from the install to come in a later upstream release. So a repo with no project file carries no stub and names the `uvx` command in its README
    - Item 3: not built. `check` reads a repo against the template, and a repo's symlinks are not part of the template. `symlink check` already exits 1 and names the fix, which a repo's tests or setup can call
    - Docs: the README's skills section, the skill's own section on adding a record, the host's docstring, and the changelog
    - Suite: 313 passed; ruff and pyrefly clean
- **2026-12-07T22:00:22-08:00** — Close gate: the full review, posted to the PR.
    - Checks at 9fd28cf, after merging the base once: ruff check, ruff format --check, pyrefly, and the suite (317 passed)
    - Review follow-up: four findings. Fixed, each at the source: a drive folder's name was joined into a path unchecked, and a name may hold a slash or `..` (now only a name that is one path component is tried, with a test); git was asked the same question twice per run (one call now returns the top and the error); the README did not say an unreadable path stops `create`. Conscious no-op: a root inside a bare repository reads `git failed`, which blocks, and no record belongs there
    - Items 4 and 5, the dropped mount of item 6, and the owner's side of item 7 are carried by plan 021 (symlink-checks-on-macos), a draft

## Retrospective

- The plan asked two install questions and built neither answer. Both were settled
  upstream, and this repo's share was one line: a higher floor on pkgskills. Asking
  where a behaviour lives before designing it saved a second implementation
- Running the checks on a real machine found what stand-in directories could not: the
  folders above a shortcut's target refuse a listing, so detection by id has to try a
  whole path and depends on the folder's name. That shaped the feature more than the
  plan's question did
- Items 11 and 12 were recorded as "not reproduced" and each took one command to
  reproduce. An item that is cheap to try is worth trying before it is written down
  as open
- A third of the checks could not be run here: macOS, a mount that drops in use, and
  an owner's account beside a shared one. They went to plan 021 with what each needs,
  so the close did not wait on a machine
- The prompt was run under a pseudo-terminal, which shows the path works and not how
  it reads to a person. The first real adoption is the better test of that
