"""Runs the script of dependabot-automerge.yml on a pull request, with stand-ins for GitHub and Dependabot."""

import json
import os
import re
import subprocess
import sys
import textwrap
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent
JOB, _, STEP = (ROOT / ".github/workflows/dependabot-automerge.yml").read_text().partition("        id: decide\n")
RUN, _, ENV = STEP.partition("        run: |\n")[2].partition("        env:\n")
SCRIPT, HANDED_OVER = textwrap.dedent(RUN), re.findall(r"^ {10}(\w+): ", ENV.partition("\n\n")[0], re.MULTILINE)
TIME_LIMIT = 60 * int(re.findall(r"timeout-minutes: (\d+)", JOB)[-1])

SHARED, OTHER = [{"filename": "web/pnpm-lock.yaml"}], [{"filename": "api/go.sum"}]
RENAMED = [{"filename": "app/package.json", "previous_filename": "web/package.json"}]
ALL_THE_API_LISTS = [{"filename": f"docs/{number}.md"} for number in range(300)]
DEPENDABOT = "dependabot[bot]"


def decide(folder: Path, world: dict[str, Any]) -> tuple[list[str], str]:
    """What it did, and what the lights say: `Merged` is green, both are only green or grey, or `Decide` is red."""
    # Each list is what happens in turn, and its last item is what goes on for good.
    usual = {
        "pr": ["OPEN head MERGEABLE"],
        "main": [[]],
        "merging": ["done"],
        "dependabot": ["takes"],
        "labeling": ["works"],
    }
    start = {"kind": "npm_and_yarn", "by": [DEPENDABOT], "gone": 0, "did": [], "asked": [], "clock": 0}
    world = usual | start | world
    (folder / "world.json").write_text(json.dumps(world))
    stand_in = f'exec "{sys.executable}" -IS "{ROOT}/tests/stand_in_gh.py"'
    for name, first in {"gh": "", "sleep": "sleep"}.items():
        (folder / name).write_text(f'#!/bin/sh\n{stand_in} {first} "$@"\n')
        (folder / name).chmod(0o755)
    env = {
        "PATH": f"{folder}:{os.environ['PATH']}",
        "WORLD": f"{folder}/world.json",
        "GITHUB_REPOSITORY": "me/repo",
        "GITHUB_SHA": "test-merge",
        "GITHUB_OUTPUT": f"{folder}/output",
        "GITHUB_STEP_SUMMARY": f"{folder}/summary",
    }
    values = {
        "ECOSYSTEM": world["kind"],
        "PR_NUMBER": "7",
        "PR_URL": "pr-url",
        "HEAD_SHA": "head",
        "BASE_REF": "main",
        "GH_TOKEN": "token",
    }
    # Only what the workflow hands over, so that a test fails when it forgets one.
    env |= {name: values[name] for name in HANDED_OVER}
    # As `shell: bash` runs it.
    ran = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", SCRIPT], env=env, check=False)
    merged = (folder / "output").exists() and "merged=true\n" in (folder / "output").read_text()
    lights = "stuck" if ran.returncode else "merged" if merged else "left"
    return json.loads((folder / "world.json").read_text())["did"], lights


@pytest.mark.parametrize(
    ("world", "did", "lights"),
    [
        pytest.param({}, ["merge", "label"], "merged", id="main has not moved"),
        pytest.param({"main": [OTHER]}, ["merge", "label"], "merged", id="another update changed other files"),
        pytest.param({"main": [OTHER], "by": [DEPENDABOT, "me"]}, ["ask"], "left", id="a person changed other files"),
        pytest.param({"main": [OTHER], "by": [None]}, ["ask"], "left", id="someone without an account did"),
        pytest.param({"main": [OTHER], "by": [f"{DEPENDABOT} and me"]}, ["ask"], "left", id="a person did in its PR"),
        pytest.param({"gone": 1}, ["ask"], "left", id="a force-push took a commit away from main"),
        pytest.param({"main": [OTHER], "by": ["me"] + [DEPENDABOT] * 250}, ["ask"], "left", id="GitHub lists not all"),
        pytest.param({"main": [SHARED]}, ["ask"], "left", id="another update changed a file of the PR"),
        pytest.param({"main": [RENAMED]}, ["ask"], "left", id="main renamed a file of the PR"),
        *(
            pytest.param(
                {"kind": kind, "main": [SHARED]}, ["merge", "label"], "merged", id=f"another update did, for {kind}"
            )
            for kind in ("docker", "docker_compose", "github_actions")
        ),
        pytest.param({"kind": "docker", "main": [OTHER], "by": ["me"]}, ["ask"], "left", id="a person, for docker"),
        pytest.param({"main": [ALL_THE_API_LISTS]}, ["ask"], "left", id="main may have changed more than GitHub lists"),
        pytest.param(
            {"main": [SHARED], "pr": ["OPEN head UNKNOWN", "OPEN head CONFLICTING"]},
            [],
            "left",
            id="conflicts, as GitHub knows a little later: Dependabot rebases it anyway",
        ),
        pytest.param({"pr": ["OPEN newer MERGEABLE"]}, [], "left", id="pushed to since"),
        pytest.param({"pr": ["CLOSED head UNKNOWN"]}, [], "left", id="closed, as another PR replaced it"),
        pytest.param({"pr": ["MERGED head UNKNOWN"]}, [], "merged", id="merged by hand"),
    ],
)
def test_merges_only_what_the_checks_have_covered(
    world: dict[str, Any], did: list[str], lights: str, tmp_path: Path
) -> None:
    assert decide(tmp_path, world) == (did, lights)


@pytest.mark.parametrize(
    ("dependabot", "requests"),
    [
        pytest.param(["takes"], 1, id="takes the first"),
        pytest.param(["ignores", "ignores", "takes"], 3, id="ignores two"),
    ],
)
def test_asks_until_dependabot_reacts(dependabot: list[str], requests: int, tmp_path: Path) -> None:
    assert decide(tmp_path, {"main": [SHARED], "dependabot": dependabot}) == (["ask"] * requests, "left")


@pytest.mark.parametrize(
    ("world", "did", "lights"),
    [
        pytest.param(
            {"merging": ["refused", "done"], "main": [[], OTHER]}, ["merge", "merge", "label"], "merged", id="elsewhere"
        ),
        pytest.param({"merging": ["refused"], "main": [[], SHARED]}, ["merge", "ask"], "left", id="in the same file"),
        pytest.param(
            {"merging": ["refused"], "pr": ["OPEN head MERGEABLE", "OPEN head CONFLICTING"]},
            ["merge"],
            "left",
            id="in the same lines",
        ),
        pytest.param(
            {"merging": ["refused"], "pr": ["OPEN head MERGEABLE", "MERGED head UNKNOWN"]},
            ["merge", "label"],
            "merged",
            id="it did merge, and reported an error",
        ),
    ],
)
def test_looks_again_when_github_reports_an_error_on_merging(
    world: dict[str, Any], did: list[str], lights: str, tmp_path: Path
) -> None:
    assert decide(tmp_path, world) == (did, lights)


def test_stays_green_when_only_the_label_fails(tmp_path: Path) -> None:
    assert decide(tmp_path, {"labeling": ["fails"]}) == (["merge", "label"], "merged")


@pytest.mark.parametrize(
    ("world", "did"),
    [
        pytest.param({"main": [SHARED], "dependabot": ["ignores"]}, {"ask"}, id="Dependabot ignores every request"),
        pytest.param({"merging": ["refused"]}, {"merge"}, id="GitHub refuses to merge it"),
    ],
)
def test_turns_red_when_it_is_stuck(world: dict[str, Any], did: set[str], tmp_path: Path) -> None:
    tried, lights = decide(tmp_path, world)
    assert (set(tried), lights) == (did, "stuck")


def test_waits_longer_before_each_request_and_gives_up_in_time(tmp_path: Path) -> None:
    did, _ = decide(tmp_path, {"main": [SHARED], "dependabot": ["ignores"]})
    world = json.loads((tmp_path / "world.json").read_text())
    waits = [later - earlier for earlier, later in pairwise(world["asked"])]
    assert did == ["ask"] * 5
    assert all(longer > 1.5 * wait for wait, longer in pairwise(waits)), waits
    # The job's time limit would end it without a word on why it is stuck.
    assert world["clock"] < 0.8 * TIME_LIMIT
