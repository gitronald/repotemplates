"""The publish workflow checks the tag against the built version.

Both copies carry the step: the template's, which scaffolded repos receive, and
this repo's own. The step's script is run here against a scratch ``dist/``.
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = [
    "template/.github/workflows/publish.yml",
    ".github/workflows/publish.yml",
]
STEP_NAME = "      - name: Check the tag names the built version"
RUN_INDENT = " " * 10


def step_script(workflow: str) -> str:
    """The ``run`` block of the tag check in ``workflow``."""
    lines = (ROOT / workflow).read_text().splitlines()
    start = lines.index(STEP_NAME)
    assert lines[start + 1] == "        run: |"
    body: list[str] = []
    for line in lines[start + 2 :]:
        if line.strip() and not line.startswith(RUN_INDENT):
            break
        body.append(line[len(RUN_INDENT) :])
    return "\n".join(body) + "\n"


def run_step(
    workflow: str, tmp_path: Path, tag: str, files: list[str]
) -> subprocess.CompletedProcess[str]:
    """Run the step as the runner does (``bash -e``) with ``tag`` pushed."""
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in files:
        (dist / name).write_text("")
    return subprocess.run(
        ["bash", "-e", "-c", step_script(workflow)],
        cwd=tmp_path,
        env={"PATH": os.environ["PATH"], "GITHUB_REF_NAME": tag},
        capture_output=True,
        text=True,
        check=False,
    )


def built(version: str, name: str = "demo_tool") -> list[str]:
    """The two files ``uv build`` writes for ``name`` at ``version``."""
    return [f"{name}-{version}.tar.gz", f"{name}-{version}-py3-none-any.whl"]


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_step_sits_between_the_build_and_the_upload(workflow: str) -> None:
    lines = (ROOT / workflow).read_text().splitlines()
    build = lines.index("      - run: uv build")
    check = lines.index(STEP_NAME)
    upload = next(
        i for i, line in enumerate(lines) if "actions/upload-artifact@" in line
    )
    publish_job = lines.index("  publish:")
    assert build < check < upload < publish_job


def test_both_copies_run_the_same_script() -> None:
    assert step_script(WORKFLOWS[0]) == step_script(WORKFLOWS[1])


@pytest.mark.parametrize("workflow", WORKFLOWS)
@pytest.mark.parametrize(
    ("tag", "version"),
    [("v1.2.0", "1.2.0"), ("v1.2.0rc1", "1.2.0rc1"), ("v0.3.0a2", "0.3.0a2")],
)
def test_matching_tag_passes(
    workflow: str, tmp_path: Path, tag: str, version: str
) -> None:
    result = run_step(workflow, tmp_path, tag, built(version))
    assert result.returncode == 0, result.stdout
    assert result.stdout == ""


@pytest.mark.parametrize("workflow", WORKFLOWS)
@pytest.mark.parametrize(
    ("tag", "version"),
    [
        ("v1.2.0", "1.1.0"),  # a tag on the wrong commit
        ("v1.2.0", "1.2.0a1"),  # a stable tag on a prerelease tree
        ("v1.2.0", "11.2.0"),  # the version ends with the tag's, and is not it
        ("v1.0.0-rc1", "1.0.0rc1"),  # a tag not in the normalised form
        ("v", "1.2.0"),  # a tag with no version in it
    ],
)
def test_mismatched_tag_fails_and_names_both_sides(
    workflow: str, tmp_path: Path, tag: str, version: str
) -> None:
    result = run_step(workflow, tmp_path, tag, built(version))
    assert result.returncode == 1
    assert result.stdout.count("\n") == 1  # one annotation, on one line
    assert result.stdout.startswith(f"::error::tag {tag} does not name")
    assert f"demo_tool-{version}.tar.gz" in result.stdout


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_empty_dist_fails(workflow: str, tmp_path: Path) -> None:
    result = run_step(workflow, tmp_path, "v1.2.0", [])
    assert result.returncode == 1
    assert result.stdout.startswith("::error::tag v1.2.0 does not name")


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_a_wheel_alone_does_not_pass(workflow: str, tmp_path: Path) -> None:
    result = run_step(
        workflow, tmp_path, "v1.2.0", ["demo_tool-1.2.0-py3-none-any.whl"]
    )
    assert result.returncode == 1
