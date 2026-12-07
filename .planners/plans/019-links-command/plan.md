---
id: 19
slug: links-command
status: done
branch: feature/019-links-command
created: 2026-12-07T13:19:11-08:00
concluded: 2026-12-07T14:15:46-08:00
pr: https://github.com/gitronald/repotemplates/pull/81
---

# Add a symlink command that sets up a repo's symlinks into cloud-synced folders

## Plan

### Goal

Some repos keep data out of git in a cloud-synced folder (a Google Drive shared drive, a
folder in someone's My Drive, a Dropbox folder) and reach it through a gitignored
symlink. Every checkout needs that link made by hand: a fresh clone, a second machine,
a collaborator's laptop, each new worktree. The usual instruction is an `ln -s` line in
a README with one person's mount path in it, which is wrong on every other machine.

Add a command that makes those links for anyone who uses the repo:

```bash
uvx repotemplates links create
```

The repo commits a small record of what it links to, named the way the drive names it.
The command finds where that drive is mounted on this machine, makes the links, and
proves each one reads. Nothing in the repo holds a machine's path.

### Why here

- This package is already the thing a repo's setup comes from, it has a CLI that runs
  with `uvx` and needs no clone, and it ships skills that print from the installed
  release
- One implementation. The alternative, a script copied into each repo, is how hand-made
  versions of this drift apart: a survey of several repos that link a synced folder
  found two skills written for the purpose that disagreed on nearly every case, and
  several READMEs with a pasted `ln -s`
- The command reads only the record, so it works in a repo that was not scaffolded
  from the template and in one that is not a Python project

### What ships in a repo that needs it

- The record (below), committed
- A line in its README naming the command
- Optionally the skill's stub, written by `repotemplates install --local`

A repo with no record is untouched: the template does not gain the file, and the
command says there is nothing to link.

### The record

One committed file at the repo root. The name and whether it is a file of its own or a
`pyproject.toml` table is open question 1; a file of its own is proposed, since a table
leaves out a repo with no `pyproject.toml`.

```toml
[[link]]
path = "data/external"             # where the link goes, relative to the repo root
kind = "shared-drive"              # shared-drive | drive-folder | dropbox
drive = "Example Team Drive"       # shared-drive: the drive's name
folder = "Data"                    # the path below the root
required = true
expect = ["README.md"]             # paths that must exist through the link
```

What each kind records, and why they differ:

| Kind | Recorded | Same for every user? |
|---|---|---|
| `shared-drive` | the drive's name and the path below it | yes: every member sees the drive at the same path under their mount |
| `drive-folder` | the folder's Drive id and name | the id is; the path is not. Its owner has it somewhere in their My Drive, and anyone it is shared with reaches it through a shortcut, under the mount's shortcut-target folder, by id |
| `dropbox` | the path below the Dropbox folder | yes for a shared folder each person keeps at the same place, otherwise set per user |

A record never holds an absolute path, a drive letter, or a home directory. The command
refuses one that does, and says which field.

`expect` is the guard against a link that looks right and is not: an empty or mistaken
target makes every later check pass on nothing, so the last step always reads
something known to be there.

### Finding the mount on this machine

In order, stopping at the first that gives a folder that exists:

1. **Another checkout of the same repo.** In a worktree, the main checkout's link is
   read and its stored target reused
2. **The user's own setting**, a file under the user's config directory that maps a
   drive or folder to a local path. This is where an unusual layout is written once
3. **Detection** of the usual locations of the sync client: under WSL, each mounted
   Windows drive that has a `Shared drives` or `My Drive` folder at its root; on macOS,
   the client's folders under `~/Library/CloudStorage` and the older `~/Google Drive`;
   for Dropbox, the folder its own config names
4. **Asking**, when the run is interactive, and saving the answer to the user's setting
   so it is asked once per machine and not once per checkout

More than one match (two accounts mounted, each with a drive of that name) is listed
and asked about, never guessed. A run with no terminal that reaches step 4 fails and
names the command to run by hand.

### Checks

Each comes from a failure someone has already had:

- **The mount is down, or the path is wrong.** A dropped mount is reported as that
  (the error differs from a missing folder), so nobody goes looking for a typo
- **A `~` that was never expanded**, which makes a directory named `~`
- **The target is missing or empty**
- **The link's path is taken**: already the right link (nothing to do), a link to
  somewhere else (reported, repointed only with `--repoint`), or a real directory
  (stop: the command never moves or deletes one)
- **The link's path is not gitignored.** A tracked symlink carries one machine's path
  into git, so the command stops and names the ignore line to add
- **A worktree has no link**, the commonest of all: `check --worktrees` lists every
  checkout of the repo and what each lacks

The command makes links and nothing else. It never creates, moves, or deletes anything
in a synced folder, where every write is an upload.

### Commands

Proposed shape, open question 2:

| Command | Does |
|---|---|
| `repotemplates links check [repo]` | read-only: each recorded link and its state; exit 1 when a required one is missing or fails `expect` |
| `repotemplates links create [repo]` | make what is missing, then run the checks |

`--json` on both, as `check` and `upgrade` have. `check` exiting non-zero is what lets
a repo's tests or setup name a missing link and the command that fixes it, in place of
failing on a missing path.

A worktree hook can call `links create` so a new worktree gets its links with no
session involved. Wiring that into any tool that makes worktrees is outside this plan.

### The skill

A bundled `setup-links` skill, a thin wrapper: it runs `check`, explains what it found,
and handles the cases that need a person (two matches, a real directory in the way, a
target that does not exist yet). The command stays complete without it.

The three skills shipped today each act on another repo, so their stubs install
globally. This one acts on the repo it is run in, so it is the first where
`install --local` is the expected route, and `host.py`'s note on that needs revising.

### Platforms

WSL, macOS, and Linux. Native Windows is out: making a symlink there needs a privilege
most accounts lack. Linux has no official Drive client, so on Linux a Drive link
resolves through the user's setting or not at all.

### Order

1. Settle open questions 1 to 4
2. The record: parsing, validation, and the refusal of machine paths
3. Resolution: reuse from another checkout, the user's setting, detection, asking
4. `links check`, then `links create`, with tests on a scratch repo and a scratch
   directory standing in for a mount. No test touches a real synced folder
5. The skill, and the `--local` note
6. README and CHANGELOG

### Out of scope

- Deciding what data belongs in a synced folder
- Moving data onto a drive, or between drives
- Mounting a drive or installing a sync client
- Code in a repo that reads a mount path from its own config. The command gives such
  code one link to read through; changing the code is that repo's work

### Risks

- **Detection guesses wrong.** It is third in the order, never chooses between two
  matches, and `expect` runs after it
- **The package grows past its name.** A links command is repo setup, which is what
  the package is for, but it is the first command about a checkout's data and not its
  tooling. If it grows, it is extracted into a package of its own and this one keeps
  a thin call to it
- **A record names a drive.** A drive's or folder's name is in git. For a public repo
  that may be more than the owner wants shown; the docs say so

### Not verified

- The `drive-folder` kind. That a shared My Drive folder appears under the mount's
  shortcut-target folder by id is taken from one working link on one machine. It needs
  a check from a second account before the kind is built
- The macOS locations, which are from documentation and one existing skill's text, not
  from a machine
- Dropbox's config file as the way to find its folder on each platform

## Log

- **2026-12-07T13:24:00-08:00** — Activated.
  - Branch: `feature/019-links-command`
  - Base: `dev` at `71f825c`
  - Worktree: `.worktrees/019-links-command`
  - PR: pending
- **2026-12-07T13:47:52-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/81
- **2026-12-07T13:48:02-08:00** — Implemented steps 2 to 6 in seven commits, a099fca to 72f1b8e, by a delegated agent; checks re-run by the session at 72f1b8e: ruff clean, pyrefly 0 errors, pytest 289 passed.
  - What was done: the record and its validation, the user's setting and detection, link states, resolution, links check and links create, the setup-links skill, README and CHANGELOG. The code is a links package beside cli.py with one module per piece
  - Departures from the spec: create takes a target option of the form LINK=FOLDER, since a session has no terminal to answer a prompt in. The setting has a per-folder table for Dropbox, read and never written. Saving an answer rewrites the setting file and drops its comments. check reads links and does not resolve targets, so a link pointing somewhere else is reported by create. Exit 1 covers any required link that is not ok, which includes one git does not ignore. Other checkouts means every checkout, main first, and a disagreement is asked about. expect is optional. The repo's own guidance file was updated to list the new command and skill, which the plan did not name
  - Surprises: an ignore line with a trailing slash does not cover a symlink, because git sees a symlink as a file, so the command suggests an anchored line with no trailing slash and the README says why
  - Gaps: install with the local option writes every bundled skill's stub, not one. The local stub calls the package through the repo's own environment, so the skill route needs the package there, while the command alone runs anywhere through uvx. That falls short of the plan's claim that the skill ships with any repo that needs it
  - Not verified: macOS detection; Dropbox's config on a real install on any platform; detection over real WSL drive mounts, and what a real dropped mount returns; the drive-folder kind against a real shared folder; the prompt in a real terminal; whether each commit before the last passes on its own. Commit 43b1793 was made while a test was failing, a piped test run having hidden it; the test has passed since and the cause was not proven
- **2026-12-07T13:48:32-08:00** — Tried on a real WSL machine at cde6b62, from a scratch repo with the user's setting pointed at an empty scratch directory. This narrows two of the items listed as not verified.
  - Dropbox: detection found the Dropbox folder through the Windows copy of its config, and create made the link; check then reported ok
  - A shared drive: two Windows drives are Drive mounts for two accounts, and both are members of the drive, so detection found two matches. With no terminal, create left the link unresolved, listed both, and named the two ways to choose. So detection alone does not settle a shared drive on a machine with two accounts that share it; the first run asks once and the answer is saved
  - Still not verified: macOS, a real dropped mount (the mount was back up by this run), the drive-folder kind, and the prompt in a real terminal
- **2026-12-07T13:48:37-08:00** — Implemented: 10 commits ahead of `dev`.
- **2026-12-07T13:56:35-08:00** — Reactivated: back to active after review.
- **2026-12-07T14:03:21-08:00** — Review round, first change: renamed the feature from links to symlink, so the names say what it makes. Commits 99a4644 (moves) and f59081c (names and prose); checks re-run by the session at f59081c: ruff clean, pyrefly 0 errors, pytest 289 passed.
  - The names now: the command group is symlink, with check and create. The record is a dot-file named symlinks.toml at the repo root, with a symlink table per entry. The user's setting is symlinks.toml in the package's config folder. The skill is setup-symlinks. The package directory and the test files carry the same name
  - The command is singular and the file plural, as git has submodule and its gitmodules file
  - No alias and no fallback for the old names, set by the owner: nothing had been released
  - The plan's text above, its slug, and the branch keep the old name, since a spec is left as written and a slug is fixed. Read links in the spec as symlink
  - Changed for a caller: the JSON report's array of entries is keyed symlinks, and the target option's help reads PATH=FOLDER
  - Not verified: a local skill install was not re-run by hand under the new skill name; the suite's local-install test covers it
- **2026-12-07T14:16:12-08:00** — Review gate before the close, at 4c93439: the full review of the PR diff, the first full read of the source by anyone but the agent that wrote it. Four finders (correctness, simplification, test coverage, docs), each candidate then checked against the code or with a probe in a scratch directory by the closing session, not by separate verifiers. 22 findings, posted to the PR as a comment. Checks at 4c93439: ruff clean, format clean, pyrefly 0 errors, pytest 299 passed (289 before, 10 new).
  - Commits: 1178e78 (the setting's tables read the record's kinds), 9fc2d06 (the code fixes and their tests), 0a0a685 (README and skill wording), 4b2fa85 (the CI wheel check), 4c93439 (the merge of dev, which brought plan 020's file and nothing else)
  - Review follow-up, fixed with a test each: a superscript digit at the prompt passed isdigit and crashed int, so only ASCII digits are a pick now. The suggested ignore line was the path verbatim and did not match a path with a glob character, a backslash, or a trailing space, so those are escaped. A symlink that loops back on itself read as mount-down and now reads target-missing, naming the loop. A parent-link row also told the person to add an ignore line, because git cannot answer below a symlinked directory, and no longer does. The .git guard on a recorded path ignores case. A repoint whose rename fails removes its temporary symlink
  - Review follow-up, fixed with no test of its own: the CI step that checks the wheel now lists the setup-symlinks prompt (the step is the test). The README and the skill said create makes symlinks and nothing else, that both commands read only the record, and that the target option always saves the root, and each sentence now says what the code does. The usage-error test runs with the scratch machine. The setting's table names were a second copy of the record's kinds
  - Handed to plan 020, since each changes a detection check: outside a Drive mount, any empty directory above a missing target reads as a dropped mount. A real folder whose name starts with a tilde reads as an unexpanded tilde and cannot be linked by any route. A permission error at a symlink's path is a traceback, not reproduced. A git that fails for a reason other than no repo reads as no git, which skips the ignore guard, not reproduced
  - Conscious no-ops: the setting is saved before the symlink is made, and the saved folder was checked to exist, so the entry is true of the machine either way. create reads git state twice per symlink, a small cost for a handful of symlinks. The git and table helpers parallel private ones in the check and render modules, and sharing them means reshaping those. The STATES tuple and the raw field have no reader. The target option splits at the first equals sign and takes a folder with dot-dot as written. Test names and a loop variable say link, the common noun, and no old command, file, or skill name remains outside this plan
  - Departure from the review skill: it asks for a verifier agent per file, and the closing session verified the candidates itself, having read every source file. Five were reproduced by probe (the digit, the loop, the ignore line, the parent-link hint, the .git case), and the cleanup test was seen to fail with its fix taken out
  - Not verified: the CI change, which runs only on the pushed branch. The escaped ignore line was tried on Linux's git only

## Handoff

State: closed. Everything is implemented, reviewed, committed, and pushed on
`feature/019-links-command`; what remains is the merge of the PR. The feature was renamed
from links to symlink in the review round, so read "links" in the spec above as
"symlink": the command group is `repotemplates symlink` (`check`, `create`), the record is
`.symlinks.toml` with `[[symlink]]` tables, the user's setting is
`repotemplates/symlinks.toml`, the skill is `setup-symlinks`, and the package is
`src/repotemplates/symlinks/`. There is no alias for the old names: nothing was released.

Open questions, numbered once:

1. The record's file name, and a file of its own (proposed) or a `pyproject.toml` table.
   **Answered 2026-12-07:** a file of its own, `.symlinks.toml` at the repo root
2. The command's shape: a group with `check` and `create` (proposed), or one command
   with a flag. **Answered 2026-12-07:** the group, named `symlink`
3. Where the user's setting lives, and its format. **Answered 2026-12-07:** TOML, at
   `repotemplates/symlinks.toml` under `$XDG_CONFIG_HOME`, or under `.config` in the home
   directory when that is unset, on every platform, so no dependency is added to find it
4. `expect` as a list of paths (proposed) or a command the repo supplies. Paths are
   simpler and run no code from the record. **Answered 2026-12-07:** paths
5. Whether `repotemplates check` also reports symlink state for a repo that has a
   record. **Handed to plan 020** (`symlink-skill-reach-and-detection-checks`), its
   item 3. Not built; `check` is unchanged
6. How the `drive-folder` kind resolves for the folder's owner, who has no shortcut.
   **Answered 2026-12-07, for the first version:** through another checkout's symlink,
   the user's setting, or asking, for the owner and for everyone else. Detection of a
   shortcut target by id is not built until it is checked from a second account, which
   is plan 020's item 7

Handed to plan 020, which owns every item this plan leaves open:

- Question 5, above
- The skill does not reach every repo the command does: a stub written by
  `install --local` calls `uv run repotemplates`, so it needs the package in the repo's
  own environment, while the command alone runs anywhere through `uvx`
- `install --local` writes every bundled skill's stub, not `setup-symlinks` alone
- Four findings of the closing review, each a change to a detection check, so not made
  here. Plan 020's text was written before the review and does not list them yet:
  - outside a Drive mount, any empty directory above a missing target reads as
    `mount-down`, whether or not it is a mount point
  - a real folder whose name starts with `~` reads as an unexpanded `~`, and cannot be
    linked through the setting, an answer, or `--target`
  - a permission error at a symlink's path, here or in another checkout, ends in a
    traceback and not an exit code
  - a `git` that fails for a reason other than "not a repository" reads as `no git`,
    which skips the ignore guard

Not verified, all with plan 020:

- Detection on macOS, which is from documentation and has not run on a machine
- Dropbox's own config as the way to find its folder on macOS and Linux. Under WSL it
  was tried once on a real install and found the folder
- A real dropped mount: which error it gives, and whether it reads `mount-down`
- The `drive-folder` kind against a real shared folder, from the owner's account or a
  second one
- The prompt in a real terminal. Tests drive it through a stand-in asker
- The last two of the four review findings above, which were read from the code and
  not reproduced
- The escaped ignore line on a git other than Linux's
- Whether each commit before the branch's tip passes the checks on its own

Next: nothing in this plan. Plan 020 starts with its checks on real machines.

## Retrospective

- The spec's four checks on a symlink's path held up, and the surprise was git, twice:
  an ignore line with a trailing slash does not cover a symlink, and git cannot answer
  for a path below a symlinked directory. Both showed up as advice the command gave that
  could not work, which a test of the state alone does not catch. Testing the advice
  (add the line the command names, then ask git) is what found the second one
- The rename from links to symlink cost two commits because nothing was released. It
  was raised only once the README showed the names in use, so for a new command, writing
  the README's first paragraph before the code would surface a naming objection earlier
- `create --target` was not in the spec and turned out to be the route a session uses
  every time, since a session has no terminal. A plan for a command that asks questions
  should say from the start how it is answered without one
- One machine could not check most of what detection claims, and the try on a real WSL
  machine changed the picture at once (two accounts, two matches). The unverified items
  were listed as the work went and given a plan of their own, which let this one close
  without pretending to them
- The implementation was delegated and first read in full at the close. The review
  found one crash and several wrong hints, all small, and no change to the design. A
  read at the halfway point, after resolution and before the command, would have cost
  less than carrying the findings to the end
