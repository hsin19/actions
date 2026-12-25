"""Each check meets a mistake planted in a throwaway repository: finding nothing looks the same as never running."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

LINT_REPO = Path(sys.executable).with_name("lint-repo")
COPIED, REQUIRED = (Path(__file__).parent.parent / "src/lint_repo" / folder for folder in ("copied", "required"))
COMMIT = "3d3c42e5aac5ba805825da76410c181273ba90b1"
WORKFLOW = """\
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: {uses}
      - run: echo "{expression}"
"""
TASKFILE = """\
version: '3'

tasks:
  check:
    - task: check:slim
  check:slim:
    - run-checks task lint test
  fix:
    - echo
"""
SINGLE_QUOTES = '\n[tool.ruff.format]\nquote-style = "single"\n'

GOOD = {
    "ok.sh": '#!/bin/bash\n# not $HOME中文\nif true; then\n    echo "${HOME}中文"\nfi\n',
    ".github/workflows/ok.yml": WORKFLOW.format(uses=f"actions/checkout@{COMMIT} # v7.0.1", expression="hello"),
    ".github/workflows/own.yml": WORKFLOW.format(uses="./.github/actions/x", expression="hello"),
    "ok.md": "# Title\n\n- one\n  - two\n",
    "project/pyproject.toml": (REQUIRED / "pyproject.toml").read_text() + SINGLE_QUOTES,
    "project/own_style.py": "print('linted by the project itself')\n",
    "script.py": '"""全形標點，沒問題。"""\n',
    "pnpm-lock.yaml": 'lockfileVersion:    "9.0"\n',
    "web/vite.shared.ts": (COPIED / "vite.shared.ts").read_text(),
    "web/tsconfig.json": (REQUIRED / "tsconfig.json").read_text(),
    "web/worker/tsconfig.json": '{"extends": "../tsconfig.json", "compilerOptions": {"types": []}}',
    "web/worker/tsconfig.all.json": '{"files": [], "references": [{"path": "./tsconfig.json"}]}',
    "web/theirs.json": '{"formatted":    "by vp"}\n',
    "Taskfile.yml": TASKFILE,
}
# What to plant, and what has to be said about it.
BAD = {
    "quoting.sh": ("#!/bin/bash\necho $1\n", "SC2086"),
    "no-extension": ("#!/usr/bin/env bash\necho $2\n", "In no-extension line 2"),
    "race.sh": ("#!/bin/bash\nset -o pipefail\nfind . | grep -q x\n", "SC2337"),
    "indent.sh": ("#!/bin/bash\nif true; then\n  echo\nfi\n", "+++ indent.sh"),
    "braces.sh": ('#!/bin/bash\necho "$HOME中文"\n', "braces.sh:2"),
    ".github/workflows/expression.yml": (
        WORKFLOW.format(uses="./x", expression="${{ nonsense.x }}"),
        'undefined variable "nonsense"',
    ),
    ".github/workflows/tag.yml": (
        WORKFLOW.format(uses="someone/tool@v2", expression="x"),
        "tag.yml:6: someone/tool@v2",
    ),
    ".github/actions/x/action.yml": (
        "runs:\n  using: composite\n  steps:\n    - uses: someone/tool/sub@v2 # v2\n",
        "x/action.yml:4: someone/tool/sub@v2",
    ),
    "table.md": ("|a|b|\n|-|-|\n|long|1|\n", "table.md"),
    "config.yaml": ('a:    "1"\n', "config.yaml"),
    "imports.py": ("import sys\nimport os\n\nprint(os, sys)\n", "I001"),
    "layout.py": ("print( 1 )\n", "+print(1)"),
    "width/pyproject.toml": (
        "[tool.ruff]\nline-length = 100\n",
        "width/pyproject.toml: ruff.line-length has to be 120",
    ),
    "codes/pyproject.toml": (
        '[tool.mypy]\nstrict = true\nenable_error_code = ["exhaustive-match"]\n',
        "codes/pyproject.toml: mypy.enable_error_code lacks ignore-without-code, unused-awaitable",
    ),
    "web/vite.shared.ts": ("export const fmt = {};\n", "web/vite.shared.ts: lint-repo --fix copies it"),
    "web/tsconfig.app.json": (
        '{\n  // "comment"\n  "extends": "@tsconfig/svelte/tsconfig.json",\n'
        '  "compilerOptions": {"strict": true,},\n}\n',
        "web/tsconfig.app.json: noUncheckedIndexedAccess has to be true",
    ),
    "Taskfile.yml": (
        'version: "3"\n\ntasks:\n  check:\n    - echo\n',
        "Taskfile.yml lacks check:slim, fix, run-checks",
    ),
}


def lint(repository: Path, files: dict[str, str], *arguments: str, **env: str) -> subprocess.CompletedProcess[str]:
    if not (repository / ".git").exists():
        subprocess.run(["git", "init", "--quiet", repository], check=True)
    for name, content in files.items():
        (repository / name).parent.mkdir(parents=True, exist_ok=True)
        (repository / name).write_text(content)
    return subprocess.run(
        [LINT_REPO, *arguments], cwd=repository, env={**os.environ, **env}, capture_output=True, text=True, check=False
    )


def test_accepts_what_follows_the_standard(tmp_path: Path) -> None:
    result = lint(tmp_path, GOOD)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture(scope="module")
def report(tmp_path_factory: pytest.TempPathFactory) -> str:
    result = lint(tmp_path_factory.mktemp("bad"), {name: content for name, (content, _) in BAD.items()})
    assert result.returncode == 1
    return result.stdout


@pytest.mark.parametrize("name", BAD)
def test_reports(name: str, report: str) -> None:
    assert BAD[name][1] in report


def test_reports_a_command_missing_from_package_json(tmp_path: Path) -> None:
    result = lint(tmp_path, {"package.json": '{ "scripts": { "check": "run-checks", "fix": "x" } }\n'})
    assert "package.json lacks check:slim" in result.stdout


def test_fix_repairs_layout_pins_and_copies(tmp_path: Path) -> None:
    # Git reads this folder instead of GitHub, so the action's releases are the ones made here.
    action = tmp_path / "github/someone/tool"
    action.mkdir(parents=True)
    git = ("git", "-C", str(action), "-c", "user.name=x", "-c", "user.email=x", "-c", "commit.gpgsign=false")
    subprocess.run([*git, "init", "--quiet"], check=True)
    for version in ("v2.9.0", "v2.10.0", "v3.0.0"):
        subprocess.run([*git, "commit", "--quiet", "--allow-empty", "-m", version], check=True)
        subprocess.run([*git, "-c", "tag.gpgsign=false", "tag", "-a", version, "-m", version], check=True)
    commit = subprocess.check_output([*git, "rev-parse", "v2.10.0^{}"], text=True).strip()

    by_hand = {name for name in BAD if name.endswith(("pyproject.toml", "tsconfig.app.json"))} | {
        *("quoting.sh", "no-extension", "race.sh", "braces.sh", ".github/workflows/expression.yml", "Taskfile.yml")
    }
    repository = tmp_path / "repository"
    result = lint(
        repository,
        {name: content for name, (content, _) in BAD.items() if name not in by_hand},
        "--fix",
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0=f"url.file://{tmp_path}/github/.insteadOf",
        GIT_CONFIG_VALUE_0="https://github.com/",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"- uses: someone/tool@{commit} # v2.10.0\n" in (repository / ".github/workflows/tag.yml").read_text()
    assert f"- uses: someone/tool/sub@{commit} # v2.10.0\n" in (repository / ".github/actions/x/action.yml").read_text()
    assert lint(repository, {}).returncode == 0
