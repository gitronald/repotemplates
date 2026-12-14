---
id: 22
slug: typer-plain-output-in-ci
status: done
branch: feature/022-typer-plain-output-in-ci
created: 2026-12-08T02:12:20-08:00
concluded: 2026-12-13T17:27:24-08:00
pr: https://github.com/gitronald/repotemplates/pull/93
---

# Turn off typer's forced terminal styling in the template's test workflow

## Plan

### Goal

A test that reads a typer command's `--help` or usage-error text should give the
same result in CI as on the machine it was written on. Today the scaffolded test
workflow lets typer style that text in CI only, so such a test passes locally and
fails on the first push.

### What happens

- typer's `rich_utils` forces terminal output when `GITHUB_ACTIONS`, `FORCE_COLOR`,
  or `PY_COLORS` is set in the environment. GitHub Actions sets the first on every
  run
- With it forced, `--help` and usage errors come out through Rich with ANSI codes
  between the words, inside `typer.testing.CliRunner` too. An assertion such as
  `"--finding" in result.output` then fails, because the option name is split by
  style codes
- Plain `typer.echo` and `print` output is not styled. The scaffold's own sample
  test (`template/tests/test_MODULE__NAME.py`) reads only that, so it never fails
  this way, and a new repo meets the problem with its first help-text assertion
- typer reads `_TYPER_FORCE_DISABLE_TERMINAL` and, when it is set, turns the forcing
  off. It is read once, when `typer.rich_utils` is imported
- Local reproduction, in any repo with such a test:
  `GITHUB_ACTIONS=true uv run pytest`

Seen on 2026-12-08 in a downstream repo scaffolded from this template: seven CLI
tests failed in CI on every push of a branch and passed locally. Checked against
typer 0.26.7 only.

The template ships none of this today: `template/.github/workflows/test.yml` sets
only `UV_PYTHON`, and `template/tests/` has no `conftest.py`. Repos that met the
problem each wrote their own fix, mostly a helper that strips ANSI codes from
`result.output` before every assertion.

### Decisions

1. **Set the variable in the workflow, not in a conftest.** Add
   `_TYPER_FORCE_DISABLE_TERMINAL: "1"` to the `env:` block of the `test` job in
   `template/.github/workflows/test.yml`, beside `UV_PYTHON`, with a comment that
   says why. The workflow is a pinned, template-owned file, so `repotemplates
   upgrade` carries the line to existing repos. A template-owned `tests/conftest.py`
   would collide with the conftest most repos already have
2. **The scaffold's sample test reads help text.** Add one assertion on
   `runner.invoke(app, ["--help"]).output` to `template/tests/test_MODULE__NAME.py`,
   so a scaffolded repo whose workflow lost the line fails in CI on its first push
   and not on a later, unrelated test
3. **This repo's own workflow gets the same line** (`.github/workflows/test.yml`, the
   `python` job). `tests/conftest.py`, `tests/test_host.py`, and
   `tests/test_symlinks_run.py` use `CliRunner`, and nothing here guards them
4. **Not `NO_COLOR` or `TERM=dumb`.** Step 1 checks this before the change is made:
   whether either gives plain help text while `GITHUB_ACTIONS` is set. If one does,
   prefer it, since it is a public convention and the underscore variable is
   typer's own and may change. If neither does, keep decision 1 and say so in the
   comment

### Order

1. **Check the mechanism across typer versions.** Read `typer/rich_utils.py` at the
   oldest typer the template's `pyproject.toml` allows and at the newest release:
   which variables force the terminal, which turn it off, and when each was added.
   Run the reproduction with `NO_COLOR=1` and with `TERM=dumb` (decision 4). Record
   the versions and the results in the Log
2. **Change the template workflow and the sample test** (decisions 1 and 2), then
   regenerate the manifest (`src/repotemplates/data/manifest.json`) the way the
   manifest test expects
3. **Change this repo's workflow** (decision 3)
4. **Test.** A test that scaffolds a repo and runs its tests with
   `GITHUB_ACTIONS=true` set: they pass with the workflow's variable in the
   environment, and the new help-text assertion fails without it. That failure is
   what shows the assertion guards anything
5. **Document.** A changelog entry under `[Unreleased]`; a short note in the README
   where the test workflow is described, with the local reproduction command; and
   the upgrade note below
6. **Release** through stanza, so `repotemplates upgrade` can carry it

### Upgrade note, for the changelog

- A repo that records `.github/workflows/test.yml` in its stamp table's `keep` does
  not take the line from an upgrade. Its file reads `kept-behind` after this
  release, and the line is added by hand when the change is reviewed
- A repo that already strips ANSI codes in its tests keeps working. The helpers
  become unnecessary in CI and may be removed at leisure. Removing them is not part
  of an upgrade
- A repo whose tests set the variable themselves (a line at the top of a conftest)
  may drop it once its workflow has the line. Keeping it is harmless, and it also
  covers a local run made with `GITHUB_ACTIONS=true`

### Out of scope

- Changing how the scaffolded CLI itself renders help (`rich_markup_mode`, a no-Rich
  install of typer). The fix is to the test environment only
- Help output read from a subprocess in a test. That is not `CliRunner`, and such a
  test passes its own environment
- Removing downstream repos' ANSI-stripping helpers

### Risks

- The variable is typer-internal. A typer release could rename or drop it, and CI
  help-text tests would fail again with no change here. Decision 2's assertion makes
  that failure show up in this repo's own scaffold test first
- Step 1 may find that an older typer the template allows does not read the
  variable. Then the template's lower bound on typer rises with this change, or the
  workflow sets a second variable for the older range

## Log

- **2026-12-11T21:27:24-08:00** — Activated.
  - Branch: `feature/022-typer-plain-output-in-ci`
  - Base: `dev` at `85a7834`
  - Worktree: `.worktrees/022-typer-plain-output-in-ci`
  - PR: pending
- **2026-12-11T21:30:36-08:00** — Steps 1 to 5 done on the branch. Step 1, the mechanism: `typer/rich_utils.py` forces the terminal when `GITHUB_ACTIONS`, `FORCE_COLOR`, or `PY_COLORS` is set and drops the forcing when `_TYPER_FORCE_DISABLE_TERMINAL` is set, with the same lines in 0.15.0, 0.15.4, 0.16.0, and 0.29.3 (the newest). Run with `GITHUB_ACTIONS=true` and a `CliRunner` `--help` on typer 0.9.0, 0.12.5, 0.15.0, 0.15.4, 0.16.0, 0.20.0, 0.26.7, and 0.29.3 (the four oldest with click below 8.2, which they need): help is styled with nothing else set, plain with `_TYPER_FORCE_DISABLE_TERMINAL=1`, plain with `TERM=dumb`, and still styled with `NO_COLOR=1` (colour goes, bold stays, so option names are still split). The template sets no lower bound on typer, and no version tried needs one. Decision 4 therefore applies: both workflows set `TERM: dumb`, the public convention, and not typer's own variable. `TERM` reaches every program in the job, where the typer variable reached typer alone. Step 2: the manifest is built from release tags, so it does not change until the release (`scripts/build_manifest.py --check` reads current). Step 4: `tests/test_scaffold_ci.py` fills in the shipped template, runs its tests with `GITHUB_ACTIONS=true`, and checks they pass with the workflow's `env:` values and that `test_help_is_plain_text` alone fails without them. Checks: ruff, ruff format, pyrefly, and pytest exit 0 (322 passed), also with `GITHUB_ACTIONS=true TERM=dumb`. Step 6, the release, is left for the owner's review of the PR.
- **2026-12-11T21:30:53-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/93
- **2026-12-11T21:31:56-08:00** — CI on the PR passed at 9338730 (python 3.11 and 3.14, shellcheck, the init tests on Linux and macOS, identical). This is the first run of the TERM: dumb line under GitHub Actions itself: the scaffold's tests passed there with the workflow's values and the help assertion failed without them.
- **2026-12-11T21:31:58-08:00** — Implemented: 3 commits ahead of `dev`.
- **2026-12-13T17:28:00-08:00** — Merged `dev` into the branch at 73c9930 (19 commits behind; the PR read conflicting). The one conflict was CHANGELOG.md, where this plan's `[Unreleased]` entry and dev's publish-workflow and `--version` entries sat at the same spot; both kept. Index regenerated. Full gate after the merge: ruff, ruff format, pyrefly, pytest (354 passed, also with `GITHUB_ACTIONS=true TERM=dumb`), shellcheck, portability, and init.test.sh, all exit 0.
  - Review follow-up: `/code-review` at medium on PR #93, posted to the PR. Raised: (1) `run_tests` stripped only the variables that force styling on, so an inherited `_TYPER_FORCE_DISABLE_TERMINAL=1` made the negative-control test fail spuriously (reproduced); (2) the scaffold fixture read every copied file as text, and a checkout's ignored `template/.ruff_cache/` holds binary files; (3) the workflow-env test pins the job env by exact equality. Actioned in a9d3ec9: (1) `scaffold_env()` drops every typer/rich terminal switch, tested by `test_inherited_terminal_switches_do_not_reach_the_scaffold`; (2) `fill_template()` copies without `__pycache__`, `.*_cache`, `.venv`, and `uv.lock`, tested by `test_fill_skips_strays_a_checkout_can_hold` (fails with UnicodeDecodeError when the ignore is removed). Conscious no-ops: (3) kept, since a new env variable should make the author check the negative-control run; also rejected were running only the help test in the negative-control run, sharing the fill with init.sh, and a speculative regex-indent case. Gate after the fix: all exit 0, 356 passed. The `TERM: dumb` lines are unchanged.

## Handoff

- **State.** Steps 1 to 5 are done and pushed on `feature/022-typer-plain-output-in-ci`, with the
  review fixes (a9d3ec9) and this close. PR #93's CI passed at a9d3ec9. What remains is to merge
  the PR into `dev` and run `planners finish 022`.
- **Release (step 6): not done, and it stays with the owner.** Cut it with stanza once the PR is
  merged, then regenerate the release manifest on `dev` as `CLAUDE.md` describes. Until then,
  `repotemplates upgrade` does not carry the `TERM: dumb` line to existing repos.
- **Open questions:** none.
- **Handed elsewhere:** a downstream rollout of this fix to repos scaffolded from the template is
  tracked outside this repo.
- **Not verified:** typer releases beyond the range step 1 tried (0.9.0 to 0.29.3); whether a later
  typer or rich release still gives plain help under `TERM=dumb` (the sample test's help assertion
  is the guard); and an upgrade of a real repo that lists `.github/workflows/test.yml` in `keep`
  (the changelog tells such a repo to add the line by hand).

## Retrospective

- Decision 4's check changed the design. The plan expected typer's own variable, but `TERM=dumb`
  gave plain help on every typer tried, and it is a public convention, so the workflows use it.
  `NO_COLOR` was the trap: colour goes and bold stays, so option names are still split.
- Step 2's manifest regeneration was a misreading. The manifest is built from release tags, so it
  changes at release time, not with the template edit.
- The scaffold test ran on two things in the developer's environment: inherited terminal
  switches and the checkout's stray files. The review caught both. A test that shells into a
  copied template should start from a scrubbed environment and the shipped file set.
- The branch sat implemented while `dev` moved 19 commits ahead, and the only real conflict was
  adjacent changelog entries. Closing soon after the PR's CI passes would avoid the catch-up merge.
