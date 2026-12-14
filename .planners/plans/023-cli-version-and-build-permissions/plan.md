---
id: 23
slug: cli-version-and-build-permissions
status: done
branch: feature/023-cli-version-and-build-permissions
created: 2026-12-08T03:17:38-08:00
concluded: 2026-12-13T15:36:55-08:00
pr: https://github.com/gitronald/repotemplates/pull/94
---

# Add a --version option to the scaffold CLI and read-only permissions to the publish build job

## Plan

### Goal

Two small gaps in what the template ships, both found while a hand-built
package was adopted at 0.21.1 and then released:

1. **No `--version`.** The scaffold's `MODULE__NAME/cli.py` is a Typer app with
   one `hello` command and no version option, and `MODULE__NAME/__init__.py` is
   empty. A release check that runs `<command> --version` to confirm the
   installed tool is at the release therefore fails on every scaffolded
   package until its author adds the flag, and install-template never asks for
   one: its sync matrix marks `MODULE__NAME/` as `never`.
2. **The publish `build` job has no `permissions` block.** In
   `template/.github/workflows/publish.yml` the `publish` job declares
   `id-token: write` and `contents: read`, and the `build` job declares
   nothing, so it runs with the repository's default token scope. `test.yml`
   and `renovate.yml` both set `contents: read` at the top. A security review
   of a release PR flagged it, and the adopting repo fixed its own copy, which
   then reads `kept` against the template.

### Decisions

1. **The scaffold CLI gets a root `--version`.** A Typer callback, eager, that
   prints `PROJECT__NAME <version>` and exits 0: the same shape as this
   package's own `repotemplates --version`. The version is read from the
   installed distribution's metadata (`importlib.metadata.version`), not from a
   `__version__` constant, so there is one source (`pyproject.toml`) and
   nothing for a release bump to keep in step. In a source tree that was never
   installed, where there is no metadata, it prints `0+unknown`.
2. **The output format is fixed: `<name> <version>` on one line**, the version
   as PEP 440 writes it, with no `v` prefix. A check that reads it can then
   match the release exactly. Say so in the scaffold's docstring and in
   install-template.
3. **The scaffold test covers it.** `tests/test_MODULE__NAME.py` gains a test
   that `--version` exits 0 and prints the package name. Adding a callback
   changes how the bare app runs (`runner.invoke(app)` with one command), so
   the existing `test_hello` is re-read against it and adjusted if it must be.
4. **An upgrade asks for the flag; it does not write it.** `MODULE__NAME/`
   stays `never` in the sync matrix: the CLI is the repo's own code.
   install-template gains a note for a **package** with a `[project.scripts]`
   entry: run the command with `--version`; when it fails, add the option in
   the repo's own CLI (the scaffold's callback is the reference, for Typer),
   with a test, as a commit of its own, and name it in the PR body. A repo
   whose CLI is not Typer, or that has no console script, is left alone and
   the PR says so. `check` does not track it: it is behaviour, not a
   template-owned file.
5. **`build` takes `permissions: contents: read`**, at the job, beside the
   `publish` job's own block. Job-level keeps each job's grant next to what it
   does, and leaves `publish` as it is. It is a body change to `publish.yml`,
   so a repo on the earlier copy reads `matches` and the mechanical pass
   replaces it.
6. **A repo that already added the block needs no question.** Its copy reads
   `kept` at an earlier release, then `kept-behind` once this ships. When its
   file equals the new template's, the upgrade drops the `keep` entry and the
   row reads `current`. Check that `upgrade` and `stamp` do this, or say in
   install-template that the reviewer does.

### Order

1. Scaffold: the callback in `template/MODULE__NAME/cli.py`, the test, and a
   scaffolded project built and run to see `--version` print (`repotemplates
   init` into a scratch directory, `uv run <name> --version`).
2. `publish.yml`: the `permissions` block on `build`. Run the repo's own tests
   for `check` and `upgrade`, which compare this file against every release.
3. install-template: the `--version` note (decision 4) and, if needed, the
   `keep` note (decision 6). The skill's text is
   `src/repotemplates/prompts/install-template/SKILL.md`.
4. A test for decision 6: a repo whose `publish.yml` holds the block and a
   `keep` entry at 0.21.1 upgrades to `current` with the entry gone.
5. `CHANGELOG.md` under `[Unreleased]`, and the `check-publishing` skill and
   the trusted-publishers guide re-read for any line the `build` change makes
   stale.
6. Release as a patch. The next pass over the repos that carry the template
   then takes the `publish.yml` change mechanically and the `--version` note
   per package.

### Out of scope

- Adding `--version` to existing repos. That is each repo's own change, made
  when it next takes a template release.
- A `__version__` attribute on the scaffold package.
- Plan 018's tag-against-version check in `publish.yml`. It edits the same
  file; whichever lands second rebases on the first.

## Log

- **2026-12-13T12:17:32-08:00** — Activated.
  - Branch: `feature/023-cli-version-and-build-permissions`
  - Base: `dev` at `99d4ff4`
  - Worktree: `.worktrees/023-cli-version-and-build-permissions`
  - PR: pending
- **2026-12-13T12:21:35-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/94
- **2026-12-13T12:21:35-08:00** — Work done, at c390528 (dev not moved since activation, so no merge of the base).
  - The `--version` half (decisions 1 to 3) was already on `dev` (f00b2e6). A project scaffolded from this branch prints `<name> 0.1.0a0` for `--version` and `-V`, and its four tests pass
  - Decision 5: `build` takes `permissions: contents: read` in the template's `publish.yml`, and in this repo's own copy, which lacked it too
  - Decision 6: neither `upgrade` nor `stamp` dropped the entry, so the stamp write now does. A `keep` entry whose file reads `current` or `matches` is taken out, and named on the `stamp:` line. Only a one-line inline `keep` is edited (a comment after it stays while an entry is left); a `[tool.repotemplates.keep]` table or dotted keys are left for the reviewer, and install-template says so
  - Decision 4: the install-template note, with the output format of decision 2
  - `check-publishing` re-read: nothing stale. The trusted-publishers guide names the build job's grant
  - Checks: ruff, ruff format, pyrefly, 327 pytest tests, `tests/init.test.sh`, and `tests/portability.test.sh` pass
  - Not done: step 6, the patch release, which is the owner's
- **2026-12-13T12:21:41-08:00** — Implemented: 5 commits ahead of `dev`.
- **2026-12-13T15:42:32-08:00** — Full code review of the PR before the close. No correctness finding; three smaller points.
  - Review follow-up, fixed: the `stamp` help said a stale `keep` entry is dropped without the limit the README and changelog state, that only a `keep` written as a one-line inline table is edited (`update stamp help to name the inline keep limit`, with a test on the help text); and a 112-character line in the README's `stamp` paragraph was rewrapped.
  - Conscious no-op: `_plan_stamp_write` calls `set_stamp` twice, once plain and once with the drop, to choose its wording. Folding it into one pass would run the drop on text already converted back to CRLF, where it finds nothing, so a CRLF `pyproject.toml` would keep its stale entries. The two calls stay.
  - The keep edit was also probed on prefix pairs, single-quoted and bare keys, comments holding the entry text, an emptied list, and multi-line and trailing-comma forms; nothing was found.
  - Checks: ruff, ruff format, pyrefly, pytest 328 passed, and the portability and stubbed init tests.

## Retrospective

- Editing `keep` in place, as text, keeps the user's file as they wrote it.
  The price is a narrow contract: one-line inline tables only. That limit has
  to be stated wherever the behaviour is described, and the review found the
  one place (the help text) where it was not.
- The "simplification" the review proposed would have broken CRLF files, and
  no test would have said so. The stamp path normalises line endings and
  converts back, so the order of its steps is part of its correctness. A
  CRLF case with a `keep` entry is the test this code is missing.
- The branch needed a merge of the base before it could be reviewed on its
  own diff, because another plan had moved the same job in the workflow
  files. Small plans in one repo meet in the changelog and the workflows
  more than in the code.
