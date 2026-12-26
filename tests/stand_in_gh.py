"""Stands in for `gh` in test_dependabot_automerge.py: answers from the JSON in $WORLD, and keeps there what it did."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

FILE = Path(os.environ["WORLD"])
WORLD = json.loads(FILE.read_text())


def turn(name: str) -> Any:
    """What comes next, and the last of it for good."""
    return WORLD[name].pop(0) if len(WORLD[name]) > 1 else WORLD[name][0]


def read(what: str) -> Any:
    match what.removeprefix("repos/me/repo/"):
        case "pr-url":
            return dict(zip(("state", "headRefOid", "mergeable"), turn("pr").split(), strict=True))
        case "pulls/7/files":
            return [{"filename": "web/package.json"}, {"filename": "web/pnpm-lock.yaml"}]
        case "commits/test-merge":
            return {"parents": [{"sha": "tested-base"}, {"sha": "head"}]}
        case "commits/main":
            WORLD["changed"] = turn("main")
            return {"sha": "moved-base" if WORLD["changed"] else "tested-base"}
        case "compare/tested-base...tested-base" | "compare/tested-base...moved-base":
            return {"files": WORLD["changed"]}
        case "issues/comments/123":
            WORLD["looks"] += 1
            taken = {"takes": True, "takes late": WORLD["looks"] > 1, "ignores": False}[WORLD["request"]]
            return {"reactions": {"+1": int(taken)}}
        case _:
            sys.exit(f"the stand-in for gh knows no {what}")


def main(*arguments: str) -> str | None:
    """Why it failed, if it did."""
    match arguments:
        case "pr", "merge", *options:
            assert options[options.index("--match-head-commit") + 1] == "head", "only what was checked may be merged"
            WORLD["did"].append("merge")
            return "GraphQL: Base branch was modified." if turn("merging") == "refused" else None
        case "pr", "comment", "pr-url", "--body", "@dependabot rebase":
            WORLD["did"].append("ask")
            WORLD.update(request=turn("dependabot"), looks=0)
            print("https://github.com/me/repo/pull/7#issuecomment-123")
        case ("api", what, *options) | ("pr", "view", what, *options):
            query = options[options.index("--jq") + 1]
            subprocess.run(["jq", "--raw-output", query], input=json.dumps(read(what)), text=True, check=True)
        case _:
            return f"the stand-in for gh cannot {arguments}"
    return None


failed = main(*sys.argv[1:])
FILE.write_text(json.dumps(WORLD))
sys.exit(failed)
