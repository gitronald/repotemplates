---
id: 25
slug: stop-hook-in-submodules
status: done
branch: feature/025-stop-hook-in-submodules
created: 2026-12-29T11:17:41-08:00
concluded: 2026-12-29T11:43:58-08:00
pr: https://github.com/gitronald/repotemplates/pull/102
---

# Decide what the Stop hook checks when a session is inside a git submodule

## Plan

### Goal

Decide whether the Stop hook should check a git submodule as if it were the
project being worked in. If it should not, change the hook so a session that stops
inside a submodule checks the repo that contains it.

### Why

`template/.claude/hooks/lint-typecheck.sh` starts at the session's working
directory, walks up to the nearest `pyproject.toml`, and runs ruff and pyrefly
there through `uv run`. A submodule with its own `pyproject.toml` is therefore
treated as the project, which has two effects:

- **The wrong code is checked.** The session is held up by lint and type errors in
  another repo, or passes without the containing repo being checked at all.
- **Another repo's code can run.** `uv run` syncs the project it finds, which
  installs the dependencies that project declares and can run their build code. A
  submodule may hold code its host did not write or review.

Both need the working directory to be inside the submodule when the session stops,
so this is low severity. A submodule with no `pyproject.toml` is not affected: the
walk continues up to the containing repo.

This comes from reading the script. It has not been reproduced yet.

### Step 1: find out whether a change is needed

In a scratch repo with a submodule that has its own `pyproject.toml`:

1. Run the hook from inside the submodule, and record which root it picks and
   whether `uv run` creates an environment there.
2. Check what `git rev-parse --show-superproject-working-tree` prints from: the
   submodule, a folder below it, a submodule inside a submodule, a submodule
   checked out in a linked worktree, and an ordinary repo (expected: nothing).
3. Consider the case for the present behaviour: someone developing a submodule
   from the containing repo may want its own checks run.

If the behaviour is not reproduced, or the third point wins, record the reason in
the Log and retire the plan.

### Step 2: the likely change

- Before walking up, move the starting directory to the containing repo for as
  long as `--show-superproject-working-tree` prints a path. The loop covers nested
  submodules. The walk and the uv workspace rule then run as they do now, from
  that directory.
- The workspace rule asks git for the toplevel of the current directory. It must
  ask about the new starting directory instead, or a submodule that declares a
  workspace would be picked again.
- Keep linked worktrees working: a session in a worktree still checks that
  worktree, not the main checkout.
- Update the comment in the script that explains how the root is chosen.

An alternative is to always check `CLAUDE_PROJECT_DIR`. It is simpler, but it
checks the main checkout when the work is in a worktree, which the walk was
written to avoid.

A clone nested in a repo without being registered as a submodule is not detected
by this. Decide in step 1 whether that matters.

### Tests

Run the script against temporary repos, with a stand-in `uv` on `PATH` that
records its working directory, so the tests need no network:

- an ordinary repo, from its root and from a subfolder
- a linked worktree
- a uv workspace member
- a submodule with its own `pyproject.toml`, and one that declares a workspace
- a submodule inside a submodule
- a submodule in a linked worktree
- a directory outside any project

### Release

- Update the template manifest, so `repotemplates check` recognizes the new
  version of the hook and `upgrade` replaces an unmodified older copy.
- Add a changelog entry.

### Related question

A repo's own `ruff check .` and `pyrefly check` also descend into its submodules
unless they are excluded. Decide whether the `install-template` prompt should say
to exclude them when a repo has a `.gitmodules`. If that grows past a sentence or
two, give it its own plan.

### Out of scope

- What the hook runs, and when it runs
- Checking submodules in CI, where the template's workflow does not fetch them

## Log

- **2026-12-29T11:38:33-08:00** — Activated.
  - Branch: `feature/025-stop-hook-in-submodules`
  - Base: `dev` at `28853ed`
  - Worktree: `.worktrees/025-stop-hook-in-submodules`
  - PR: pending
- **2026-12-29T11:39:41-08:00** — Step 1 reproduced, and the owner chose the containing repo, so step 2 is built.

  - **Reproduced** in a scratch repo with a stand-in `uv`: from a submodule with its own `pyproject.toml`, a folder below it, a submodule inside it, a submodule that declares a workspace, and the same in a linked worktree, the hook ran in the submodule each time. With the real `uv` it created a `.venv` there.
  - **`--show-superproject-working-tree`** prints the direct parent from a submodule, a folder below it, and a nested submodule, the worktree's own path from a submodule in a linked worktree, and nothing in an ordinary repo or a linked worktree.
  - **Decision (owner):** check the containing repo. Accepted cost: edits made to a submodule from inside its host are not checked unless the host's own settings cover them.
  - **The hook** climbs out of submodules before the walk, and asks git for the toplevel of that starting directory. Five cases are added to `tests/init.test.sh`, beside the hook's existing root tests; four of them failed before the change, and the fifth (a repo that holds submodules, from its own folder) passed before and after.
  - **Not detected:** a clone nested in a repo without being registered, and a linked worktree made from a submodule, which keeps its own root. Both are left alone: the second is a deliberate checkout to work in.
  - **Related question:** a short note in the `install-template` prompt says to exclude submodules from ruff and pyrefly. Checked with the template's settings: both read into a submodule.
  - **Release section, corrected:** the manifest is not touched here. It lists released versions only, an install fingerprints its own template at run time, and `scripts/build_manifest.py` adds the new hook after the release is tagged.
- **2026-12-29T11:39:58-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/102
- **2026-12-29T11:40:44-08:00** — Implemented: 2 commits ahead of `dev`.
- **2026-12-29T11:43:57-08:00** — The hook, its tests, the prompt note, and the changelog entries are on PR 102.
  - Review follow-up: two findings, both actioned. No conscious no-ops.
    - The hook started from the containing repo's root, not the folder that holds the submodule, so a nested project holding a submodule was skipped. For a submodule with no `pyproject.toml` that was worse than the old hook. It now starts from that folder. Paired test: "Stop hook runs from the nested project that holds a submodule", which failed before the fix.
    - The hook's comment read as if `uv` could never run in a submodule. A session opened in the submodule itself still checks it, through `CLAUDE_PROJECT_DIR`, when the containing repo has no project. That is the existing fallback, kept, and the comment now says so.

## Retrospective

- Reproducing it first settled the plan's open question quickly: every case it listed behaved as predicted, and the real `uv` left a `.venv` in the submodule.
- The plan's likely change, moving to the containing repo's root, was wrong for a submodule inside a nested project. Its own list of tests had no such case, so the review found it and the plan did not. A change to where a walk starts needs a test for each kind of folder between the old start and the new one.
- The hook's root tests already lived in `tests/init.test.sh`, with a stand-in `uv`, so no new test harness was needed.
- The plan asked for a manifest update in the change itself. The manifest is generated from release tags, so that belongs to the step after a release, which the repo's `CLAUDE.md` already covers.
- Not verified: the hook in a live Claude Code session that stops inside a submodule. The tests run the script directly.
