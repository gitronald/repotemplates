---
id: 18
slug: publish-tag-version-check
status: done
branch: feature/018-publish-tag-version-check
created: 2026-12-07T11:15:39-08:00
concluded: 2026-12-13T14:56:39-08:00
pr: https://github.com/gitronald/repotemplates/pull/96
---

# Check the release tag against the package version before publishing

## Plan

### Goal

The publish workflow refuses to build and upload when the pushed tag does not
name the version the package declares. Today it builds whatever
`pyproject.toml` says and uploads it for any `v*` tag.

### Why

`publish.yml` runs on a `v*` tag push and never compares the tag with the
version. A tag pushed by hand on the wrong commit (`v1.2.0` on a tree whose
version is `1.1.0`, or a prerelease) uploads a distribution whose version is
not the tag's. PyPI does not let a version be uploaded twice, so the mistake
cannot be undone: the version is used up, and the tag and the index disagree
from then on.

A release cut by a release tool that bumps the version and tags the same
commit cannot hit this. The check is for every other way a tag gets pushed.

Found in a review of a repo scaffolded from this template, whose workflow is
the template's file. Both copies here lack the check:

- `template/.github/workflows/publish.yml`, which scaffolded repos receive;
- `.github/workflows/publish.yml`, this repo's own.

### Decisions

1. **The check is a step in the `build` job, after `uv build` and before the
   artifact is uploaded.** A mismatch fails the job, so `publish` (which
   `needs: build`) never runs and nothing reaches PyPI.
2. **The tag is compared with what was built, not with `pyproject.toml`.**
   The step requires a file `dist/*-<version>.tar.gz`, where `<version>` is
   the tag without its leading `v`. That checks the thing being uploaded, and
   it holds for a project whose version is dynamic (set by the build backend)
   as well as for a static one. See open question 1 for the alternative.
3. **The failure names both sides**, as a workflow error annotation: the tag,
   and the distribution files found.
4. **No new input, variable, or secret.** `GITHUB_REF_NAME` is the tag.
5. **Scaffolded repos get it by the normal template sync**, as with any other
   change to a templated file. No fleet-wide push is part of this plan.

A sketch of the step, to be settled in implementation:

```yaml
      - name: Check the tag names the built version
        run: |
          version="${GITHUB_REF_NAME#v}"
          if ! ls dist/*-"$version".tar.gz >/dev/null 2>&1; then
            echo "::error::tag $GITHUB_REF_NAME does not match the built distribution: $(ls dist)"
            exit 1
          fi
```

### Changes

- `template/.github/workflows/publish.yml` and
  `.github/workflows/publish.yml`: the step.
- Tests: assert the step is present in both files and sits between the build
  and the artifact upload. Run the step's script against a temporary `dist/`
  for a matching tag, a mismatched tag, and a prerelease tag.
- `docs/guides/trusted-publishers.md`: one paragraph on the check and what a
  failure means.
- The `check-publishing` skill prompt: mention the check where it lists what
  the workflow does, if it lists steps.
- `CHANGELOG.md`: an entry under Changed.

### Order

1. The step in the template's workflow, with its tests.
2. The same step in this repo's own workflow.
3. Docs, skill prompt, changelog.

### Out of scope

- Checking that the tag sits on the default branch, or on a merge commit.
- Checking that the version is not already on PyPI before building.
- Any other difference between this repo's workflow and the template's.

### Risks

- **A tag that spells a version differently from the build.** A tag such as
  `v1.0.0-rc1` builds `1.0.0rc1`, and the file check would fail a correct
  release. Tags written in the normalised form (`v1.0.0rc1`) pass. The guide
  says which form to use, and the prerelease test covers it.
- **A project name with a version-like suffix** could match the glob by
  accident. The pattern anchors on `-<version>.tar.gz`, which only the
  version segment ends.

## Log

- **2026-12-13T14:55:21-08:00** — Activated.
  - Branch: `feature/018-publish-tag-version-check`
  - Base: `dev` at `be605be`
  - Worktree: `.worktrees/018-publish-tag-version-check`
  - PR: pending
- **2026-12-13T14:56:32-08:00** — Added the tag check to both publish workflows.
    - Open question 1, answered by the owner on 2026-12-13: compare the tag with the built file (decision 2)
    - The step is the plan's sketch with one change: the files listed in the error are joined onto one line, since a workflow annotation is one line and `ls dist` prints one file a line
    - The non-normalised tag, listed as not verified: `v1.0.0-rc1` against a built `1.0.0rc1` fails the check, as the Risks section expected. A test asserts it, and the guide says to write the tag in the normalised form
    - Tests (`tests/test_publish_workflow.py`) read the step's script out of each workflow file and run it with `bash -e` against a scratch `dist/`: matching stable and prerelease tags pass; a tag on the wrong commit, a stable tag on a prerelease tree, a version that only ends with the tag's (`11.2.0` for `v1.2.0`), a non-normalised tag, a bare `v`, an empty `dist/`, and a wheel with no sdist all fail. The two copies' scripts are asserted equal
    - The `check-publishing` skill prompt is unchanged: it lists no workflow steps
    - Checks at this commit: ruff format, ruff check, pyrefly (0 errors), pytest (342 passed), `tests/portability.test.sh`, and `tests/init.test.sh`. Not verified: the step has not run on a GitHub runner, since that takes a tag push
    - Plan 023's branch adds a `permissions` block to the same `build` job in both files, so whichever of the two merges second may need a merge of dev first
- **2026-12-13T14:56:48-08:00** — PR opened: https://github.com/gitronald/repotemplates/pull/96
- **2026-12-13T14:56:50-08:00** — Implemented: 2 commits ahead of `dev`.
- **2026-12-13T15:42:30-08:00** — Full code review of the PR before the close. One point was raised and none needed a change.
  - Review follow-up, conscious no-op: the check passes when `dist/` holds a file ending in `-<version>.tar.gz`, so a project whose name ends in something that reads as a version prefix could in theory match a wrong tag. A built sdist is named `<name>-<version>.tar.gz` with the name normalised to underscores, so a hyphen before the version can only be the separator. No change.
  - Checks on this tip: ruff, ruff format, pyrefly, pytest 342 passed, and the portability and stubbed init tests. The step has not run on a GitHub runner.

## Handoff

**State (2026-12-13):** implemented, reviewed, and closed through its PR.
Not released.

**Question, answered by the owner on 2026-12-13:** the tag is compared with
the built file, not with the declared version.

**Not verified:** the step has not run on a GitHub runner; the tests run its
script with `bash -e` against a scratch `dist/`. A tag in a non-normalised
form (`v1.0.0-rc1` for a build named `1.0.0rc1`) fails the check, which is
the intended reading of "the tag names the built version", and is covered
by a test, not by a real release.

## Retrospective

- Comparing the tag with the file in `dist/` checks the thing that is
  uploaded. Comparing with the declared version would have read better but
  checks a declaration, and does not work for a dynamic version.
- The step is shell inside YAML, which nothing tests by default. Reading the
  script out of both workflow files and running it against a scratch `dist/`
  made it testable, and holds the template's copy and the repo's own copy to
  the same text.
- The error names the tag and lists what `dist/` holds, so the person reading
  a failed release does not need to open the log of the build step.
- Its first real run will be the next release. Until then "works on a
  runner" is an inference from the tests.
