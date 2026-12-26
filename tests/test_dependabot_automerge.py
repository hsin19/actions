"""Runs the script of dependabot-automerge.yml on a pull request, with stand-ins for GitHub and Dependabot."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent
STEP = (ROOT / ".github/workflows/dependabot-automerge.yml").read_text().partition("        id: decide\n")[2]
SCRIPT = textwrap.dedent(STEP.partition("        run: |\n")[2].partition("        env:\n")[0])

LOCKFILE, OTHER = [{"filename": "web/pnpm-lock.yaml"}], [{"filename": "api/go.sum"}]
RENAMED = [{"filename": "app/package.json", "previous_filename": "web/package.json"}]
ALL_THE_API_LISTS = [{"filename": f"docs/{number}.md"} for number in range(300)]


def decide(folder: Path, world: dict[str, Any]) -> tuple[list[str], str]:
    """What it did, and what the lights say: `Merged` is green, both are only green or grey, or `Decide` is red."""
    # Each list is what happens in turn, and its last item is what goes on for good.
    usual = {"pr": ["OPEN head MERGEABLE"], "main": [[]], "merging": ["done"], "dependabot": ["takes"], "did": []}
    (folder / "world.json").write_text(json.dumps(usual | world))
    for name, script in {"gh": f'exec "{sys.executable}" -IS "{ROOT}/tests/stand_in_gh.py" "$@"', "sleep": ""}.items():
        (folder / name).write_text(f"#!/bin/sh\n{script}\n")
        (folder / name).chmod(0o755)
    env = {
        "PATH": f"{folder}:{os.environ['PATH']}",
        "WORLD": f"{folder}/world.json",
        "GITHUB_REPOSITORY": "me/repo",
        "GITHUB_SHA": "test-merge",
        "GITHUB_OUTPUT": f"{folder}/output",
        "GITHUB_STEP_SUMMARY": f"{folder}/summary",
        "PR_NUMBER": "7",
        "PR_URL": "pr-url",
        "HEAD_SHA": "head",
        "BASE_REF": "main",
    }
    # As `shell: bash` runs it.
    ran = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", SCRIPT], env=env, check=False)
    merged = (folder / "output").exists() and "merged=true\n" in (folder / "output").read_text()
    lights = "stuck" if ran.returncode else "merged" if merged else "left"
    return json.loads((folder / "world.json").read_text())["did"], lights


@pytest.mark.parametrize(
    ("world", "did", "lights"),
    [
        pytest.param({}, ["merge"], "merged", id="main has not moved"),
        pytest.param({"main": [OTHER]}, ["merge"], "merged", id="main changed other files"),
        pytest.param({"main": [LOCKFILE]}, ["ask"], "left", id="main changed a file of the PR"),
        pytest.param({"main": [RENAMED]}, ["ask"], "left", id="main renamed a file of the PR"),
        pytest.param({"main": [ALL_THE_API_LISTS]}, ["ask"], "left", id="main may have changed more than GitHub lists"),
        pytest.param(
            {"main": [LOCKFILE], "pr": ["OPEN head UNKNOWN", "OPEN head CONFLICTING"]},
            [],
            "left",
            id="conflicts, as GitHub knows a little later: Dependabot rebases it anyway",
        ),
        pytest.param({"pr": ["OPEN newer MERGEABLE"]}, [], "left", id="pushed to since"),
        pytest.param({"pr": ["CLOSED head UNKNOWN"]}, [], "left", id="closed, as another PR replaced it"),
    ],
)
def test_merges_only_what_the_checks_have_covered(
    world: dict[str, Any], did: list[str], lights: str, tmp_path: Path
) -> None:
    assert decide(tmp_path, world) == (did, lights)


@pytest.mark.parametrize(
    ("dependabot", "requests"),
    [
        pytest.param(["takes late"], 1, id="takes a few seconds"),
        pytest.param(["ignores", "ignores", "takes"], 3, id="ignores two"),
    ],
)
def test_asks_until_dependabot_reacts(dependabot: list[str], requests: int, tmp_path: Path) -> None:
    assert decide(tmp_path, {"main": [LOCKFILE], "dependabot": dependabot}) == (["ask"] * requests, "left")


@pytest.mark.parametrize(
    ("world", "did", "lights"),
    [
        pytest.param({"merging": ["refused", "done"], "main": [[], OTHER]}, ["merge"] * 2, "merged", id="elsewhere"),
        pytest.param({"merging": ["refused"], "main": [[], LOCKFILE]}, ["merge", "ask"], "left", id="in the same file"),
        pytest.param(
            {"merging": ["refused"], "pr": ["OPEN head MERGEABLE", "OPEN head CONFLICTING"]},
            ["merge"],
            "left",
            id="in the same lines",
        ),
    ],
)
def test_looks_again_when_main_moves_at_the_moment_of_merging(
    world: dict[str, Any], did: list[str], lights: str, tmp_path: Path
) -> None:
    assert decide(tmp_path, world) == (did, lights)


@pytest.mark.parametrize(
    ("world", "did"),
    [
        pytest.param({"main": [LOCKFILE], "dependabot": ["ignores"]}, {"ask"}, id="Dependabot ignores every request"),
        pytest.param({"merging": ["refused"]}, {"merge"}, id="GitHub refuses to merge it"),
        pytest.param({"pr": ["OPEN head UNKNOWN"]}, set(), id="GitHub never says whether it can be merged"),
    ],
)
def test_turns_red_when_it_is_stuck(world: dict[str, Any], did: set[str], tmp_path: Path) -> None:
    tried, lights = decide(tmp_path, world)
    assert (set(tried), lights) == (did, "stuck")
