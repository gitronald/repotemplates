# repotemplates

## Template .claude payload

`template/.gitignore` ignores `.claude/`, so plain `git add` refuses files under
`template/.claude/`. Never use `git add -f`, and never add a `!.claude/...`
negation to `template/.gitignore`. Stage edits with
`git add template/.claude/<file> -u` and new files with
`git update-index --add`, then verify with `git ls-files template/.claude`
(`.claude/rules/template-payload.md` has the detail).

## Git hooks in this repo

The root `.pre-commit-config.yaml` carries two planners hooks: `planners-validate`
(pre-commit) and `planners-index` (post-merge). Registration is per-clone, and
`pre-commit` comes from the repo's own `.venv`, not a global install:

```bash
uv sync
uv run pre-commit install --hook-type pre-commit --hook-type post-merge
planners install --check     # both hooks should report `active`
```

A fresh clone has neither hook registered until this runs, and nothing warns about
it — commits and merges simply skip the checks.

`planners` (`uv tool install planners`) and `stanza` (its own installer) are the
tools expected to be installed globally, so the hook entries here call bare
`planners`. Everything else a
contributor needs should come from the repo: add dev tooling to the root
`pyproject.toml`'s `dev` group rather than telling people to install it
machine-wide.

## Running uv in this repo

The root `pyproject.toml` is the `repotemplates` package: the typer CLI under
`src/repotemplates/` (`check`, `upgrade`, `stamp`, `init`, `path`, `version`, the
`symlink` group from `src/repotemplates/symlinks/`, plus `skill` and `install` from
pkgskills), with `template/` and the two scaffold scripts shipped inside
the wheel as package data. The `install-template`, `install-renovatabot`,
`check-publishing`, and `setup-symlinks` skill bodies live in `src/repotemplates/prompts/`, not
`.claude/skills/`, and each is registered in `src/repotemplates/host.py`; a body
names the template as `{cli} path template`, never a checkout path, because it
is printed from an installed release. `test-init` stays in `.claude/skills/`,
since it tests this checkout. The version is `VERSION` alone: hatchling reads it
(`[tool.hatch.version]`), and stanza bumps it, so there is no second version
source. An editable install's metadata keeps the version from its last
`uv sync`; `repotemplates version` in a checkout reads `VERSION` directly.

Run the Python checks after changing `src/`, `tests/`, or `scripts/*.py`:

```bash
uv run ruff check . && uv run ruff format --check .
uv run pyrefly check
uv run pytest
```

Build releases from a clean tree: the wheel's `force-include` ships any untracked
file under `template/` too (see the comment in `pyproject.toml`; CI diffs the
wheel against `git ls-files template`).

### Release manifest

After each release, once stanza has pushed the tag, regenerate
`src/repotemplates/data/manifest.json` on `dev` and commit it: `git fetch --tags`,
then `uv run python scripts/build_manifest.py` (its docstring says what the
manifest holds). `tests/test_manifest.py` turns `dev`'s CI red until you do, and
stanza will not bump a red `dev`.

The root `.python-version` keeps the lock stable across machines whose default
Python differs. Change the pin and `uv.lock` together.

After changing `scripts/` or `template/`, run the `test-init` skill's checks and
`git ls-files -co --exclude-standard -- '*.sh' | xargs uv run shellcheck`; commit
first, the init test refuses uncommitted changes.

`template/` **is** a real, resolvable uv project of its own, and uv discovers a
project by walking up from the working directory to the nearest
`pyproject.toml`. So any uv command run from inside `template/` (`export`,
`sync`, `run`, `lock`) resolves against the template, not the root, and writes
`template/uv.lock` as a side effect. Prefer
`uv run --no-project` for one-off Python; when a dependency audit genuinely
needs the resolved set, exporting from `template/` is fine — just delete the
lock afterward. `/template/uv.lock` is gitignored so a stray one cannot be
committed, which matters because `init.sh` rsyncs `template/` into every
new project excluding only `__pycache__`.
