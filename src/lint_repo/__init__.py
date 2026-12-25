"""Holds every repository to one standard, on a laptop and in CI alike.

It covers what no language's own tools do: shell scripts, GitHub workflows, documents and config files, and whether the
settings and the commands the repositories share are still the same. The versions and the style are decided here, once.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
# Files each repository has its own copy of, and settings it has to have among its own.
COPIED, REQUIRED = HERE / "copied", HERE / "required"
# The version Vite+ ships, which formats the documents of the TypeScript repositories.
OXFMT = "oxfmt@0.83.0"
SHELLCHECK = ("shellcheck", "--external-sources", "--source-path=SCRIPTDIR")
SHFMT = ("shfmt", "--indent=4", "--case-indent", "--binary-next-line")

UNBRACED = re.compile(rb"(?<!\\)\$[A-Za-z_]\w*[\x80-\xff]")
UNBRACED_WHY = (
    "A variable directly before a non-ASCII character needs braces, ${name}: macOS's bash 3.2 takes the "
    "character for a part of the name, and stops only when it runs that line."
)
# A string, or a comment outside of one.
JSON_COMMENT = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)
USES = re.compile(r"^(\s*(?:- )?uses: )(\S+).*")
PINNED = re.compile(r"\./|hsin19/|\S+@[0-9a-f]{40} # v?\d")
UNPINNED_WHY = (
    "Pin an action to a commit, <action>@<40-digit commit> # v<version>: a tag can be moved to other code, which "
    "then runs with this repository's secrets. Dependabot updates both. lint-repo --fix looks the commit up."
)
COMMANDS = ("check", "check:slim", "fix")
COMMANDS_WHY = (
    "Every repository has the same three commands. check:slim is for after every change: all of check but the "
    "end-to-end tests, through run-checks. check is for before a pull request: all that CI runs. fix repairs."
)
DRIFTED_WHY = (
    "Not what the repositories agreed on, which hsin19/actions keeps in src/lint_repo (copied, required). Change it "
    "there, for all of them; what only this project needs goes in its own config, on top of it."
)

Problems = list[str]


def run(*command: str) -> subprocess.CompletedProcess[str]:
    # The tools this package pins are next to its Python. First in PATH, because actionlint looks shellcheck up there.
    path = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])
    return subprocess.run(command, capture_output=True, text=True, check=False, env={**os.environ, "PATH": path})


def failure(*command: str) -> Problems:
    result = run(*command)
    return [(result.stdout + result.stderr).strip()] if result.returncode else []


def listed(why: str, found: Sequence[str]) -> Problems:
    return ["\n".join([why, *found])] if found else []


def is_shell(file: str) -> bool:
    if file.endswith((".sh", ".bash")):
        return True
    with open(file, "rb") as opened:
        return re.match(rb"#!.*(?:/|env )(?:ba)?sh\s", opened.readline(200)) is not None


def shell_scripts(files: list[str], fix: bool) -> Problems:
    scripts = [file for file in files if is_shell(file)]
    if not scripts:
        return []
    if fix:
        run(*SHFMT, "--write", *scripts)
    # One shellcheck uses one core.
    cores = min(os.cpu_count() or 1, len(scripts))
    with ThreadPoolExecutor(cores) as pool:
        batches = pool.map(lambda start: failure(*SHELLCHECK, *scripts[start::cores]), range(cores))
    problems = [problem for batch in batches for problem in batch] + failure(*SHFMT, "--diff", *scripts)

    unbraced = [
        f"{script}:{number}: {line.decode(errors='replace').strip()}"
        for script in scripts
        for number, line in enumerate(Path(script).read_bytes().splitlines(), 1)
        if UNBRACED.search(line) and not line.lstrip().startswith(b"#")
    ]
    return problems + listed(UNBRACED_WHY, unbraced)


def pin(uses: str) -> str | None:
    """The newest release `uses` allows, as <action>@<commit> # <version>."""
    action, _, ref = uses.partition("@")
    repository = "/".join(action.split("/")[:2])
    releases = {}
    for row in run("git", "ls-remote", "--tags", f"https://github.com/{repository}").stdout.splitlines():
        commit, name = row.split("\t")
        # An annotated tag is listed twice; the second row, with ^{}, has the commit.
        if version := re.fullmatch(r"refs/tags/(v?\d+(?:\.\d+)*)(?:\^\{\})?", name):
            releases[version[1]] = commit
    allowed = [version for version, commit in releases.items() if commit == ref or f"{version}.".startswith(f"{ref}.")]
    if not allowed:
        return None
    newest = max(allowed, key=lambda version: [int(number) for number in version.lstrip("v").split(".")])
    return f"{action}@{releases[newest]} # {newest}"


def workflows(files: list[str], fix: bool) -> Problems:
    chosen = [file for file in files if re.fullmatch(r"\.github/.+\.ya?ml|(?:.+/)?action\.ya?ml", file)]
    lines = {file: Path(file).read_text().splitlines(keepends=True) for file in chosen}
    unpinned = [
        (file, index, match)
        for file in chosen
        for index, line in enumerate(lines[file])
        if (match := USES.match(line)) and not PINNED.match(line, match.start(2))
    ]
    if fix and unpinned:
        wanted = sorted({match[2] for _, _, match in unpinned})
        with ThreadPoolExecutor() as pool:
            pins = dict(zip(wanted, pool.map(pin, wanted), strict=True))
        for file, index, match in unpinned:
            if pinned := pins[match[2]]:
                lines[file][index] = f"{match[1]}{pinned}\n"
                Path(file).write_text("".join(lines[file]))
        unpinned = [found for found in unpinned if not pins[found[2][2]]]
    problems = listed(UNPINNED_WHY, [f"{file}:{index + 1}: {match[2]}" for file, index, match in unpinned])
    if any(file.startswith(".github/workflows/") for file in chosen):
        # Not pyflakes: whether it runs would depend on the computer.
        problems += failure("actionlint", "-no-color", "-pyflakes=")
    return problems


def documents(files: list[str], fix: bool) -> Problems:
    # A project with Vite+ formats its own.
    vite = [Path(file).parent for file in files if Path(file).name == "vite.shared.ts"]
    chosen = [
        file
        for file in files
        if file.endswith((".md", ".json", ".jsonc", ".yml", ".yaml", ".toml"))
        and not any(Path(file).is_relative_to(project) for project in vite)
    ]
    if not chosen:
        return []
    if not shutil.which("npx"):
        return ["Formatting documents needs npx: install Node.js."]
    oxfmt = ("npx", "--yes", OXFMT, "--no-error-on-unmatched-pattern", "-c", str(HERE / "oxfmtrc.json"))
    if fix:
        run(*oxfmt, *chosen)
    return failure(*oxfmt, "--check", *chosen)


def python_scripts(files: list[str], fix: bool) -> Problems:
    # A project that configures ruff lints its own.
    projects = [Path(file).parent for file in files if Path(file).name == "pyproject.toml" and "ruff" in tools(file)]
    chosen = [
        file
        for file in files
        if file.endswith(".py") and not any(Path(file).is_relative_to(project) for project in projects)
    ]
    if not chosen:
        return []
    settings = ("--quiet", "--config", str(REQUIRED / "pyproject.toml"))
    if fix:
        run("ruff", "check", *settings, "--fix", *chosen)
        run("ruff", "format", *settings, *chosen)
    return failure("ruff", "check", *settings, *chosen) + failure("ruff", "format", *settings, "--diff", *chosen)


def tools(pyproject: str | Path) -> dict[str, Any]:
    settings: dict[str, Any] = tomllib.loads(Path(pyproject).read_text()).get("tool", {})
    return settings


def tsconfig(file: Path) -> dict[str, Any]:
    text = JSON_COMMENT.sub(lambda match: match[1] or "", file.read_text())
    config: dict[str, Any] = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    return config


def compiler_options(file: Path) -> dict[str, Any]:
    """What a tsconfig sets itself and through the files it extends, but not what a package brings."""
    config = tsconfig(file)
    extended = config.get("extends", [])
    options: dict[str, Any] = {}
    for name in [extended] if isinstance(extended, str) else extended:
        if name.startswith("."):
            options |= compiler_options(file.parent / name)
    options |= config.get("compilerOptions", {})
    return options


def differences(required: dict[str, Any], actual: dict[str, Any], path: str = "") -> Problems:
    """What `actual` says differently, or not at all. What it says on top of that is its own business."""
    found = []
    for key, value in required.items():
        name = f"{path}.{key}".lstrip(".")
        if isinstance(value, dict):
            found += differences(value, actual.get(key, {}), name)
        elif isinstance(value, list):
            if missing := [each for each in value if each not in actual.get(key, [])]:
                found.append(f"{name} lacks {', '.join(missing)}")
        elif actual.get(key) != value:
            found.append(f"{name} has to be {json.dumps(value)}")
    return found


def shared_settings(files: list[str], fix: bool) -> Problems:
    drifted = []
    python = tools(REQUIRED / "pyproject.toml")
    typescript = compiler_options(REQUIRED / "tsconfig.json")
    for file in map(Path, files):
        original = COPIED / file.name
        found: Problems = []
        if file.name == "pyproject.toml":
            configured = tools(file)
            found = differences({tool: rules for tool, rules in python.items() if tool in configured}, configured)
        elif re.fullmatch(r"tsconfig.*\.json", file.name) and "compilerOptions" in tsconfig(file):
            found = differences(typescript, compiler_options(file))
        elif original.is_file() and file.read_bytes() != original.read_bytes():
            if fix:
                shutil.copyfile(original, file)
            else:
                found = ["lint-repo --fix copies it"]
        drifted += [f"{file}: {each}" for each in found]
    return listed(DRIFTED_WHY, drifted)


def commands(files: list[str], fix: bool) -> Problems:
    # The first of these that is there has the repository's commands. Without either there are none to compare.
    file = next((name for name in ("Taskfile.yml", "package.json") if name in files), None)
    if not file:
        return []
    text = Path(file).read_text()
    named = json.loads(text).get("scripts", {}) if file == "package.json" else re.findall(r"^  (\S+):", text, re.M)
    lacks = [name for name in COMMANDS if name not in named]
    if "run-checks" not in text:
        lacks.append("run-checks")
    return listed(COMMANDS_WHY, [f"{file} lacks {', '.join(lacks)}"] if lacks else [])


CHECKS: dict[str, Callable[[list[str], bool], Problems]] = {
    "shell scripts": shell_scripts,
    "workflows": workflows,
    "documents and config files": documents,
    "Python scripts": python_scripts,
    "shared settings": shared_settings,
    "commands": commands,
}


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="lint-repo", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--fix", action="store_true", help="repair what can be repaired, then report the rest")
    fix: bool = parser.parse_args().fix

    os.chdir(run("git", "rev-parse", "--show-toplevel").stdout.strip() or sys.exit("lint-repo: not a git repository"))
    listing = run("git", "ls-files", "--cached", "--others", "--exclude-standard", "-z").stdout.split("\0")
    files = [file for file in listing if file and os.path.isfile(file) and not os.path.islink(file)]

    # One at a time when repairing: a workflow gets its pins from one check and its layout from another.
    with ThreadPoolExecutor(1 if fix else len(CHECKS)) as pool:
        results = list(pool.map(lambda check: check(files, fix), CHECKS.values()))
    for name, problems in zip(CHECKS, results, strict=True):
        print("\n\n".join([f"✗ {name}", *problems]) + "\n" if problems else f"✓ {name}")
    if any(results):
        sys.exit(1 if fix else "lint-repo --fix repairs formatting, pins, and copied files; the rest is by hand.")


if __name__ == "__main__":
    main()
