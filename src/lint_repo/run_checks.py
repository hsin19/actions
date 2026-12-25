"""Runs a repository's checks at the same time. Shows how long each took, and the output of those that failed.

    run-checks "pnpm run" format:check lint test
    run-checks task build then test:unit test:repo

The first argument is what runs a check, the others are the checks. Those after a `then` wait for those before it.
"""

import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

LIMIT = 30


def environment() -> dict[str, str]:
    # uvx puts this package's own tools first. A check has to find the repository's Python and ruff instead.
    # Nothing else changes, not even to keep the colors: with FORCE_COLOR, tests that read a tool's output fail.
    own = str(Path(sys.executable).parent)
    path = [folder for folder in os.environ.get("PATH", "").split(os.pathsep) if folder != own]
    return {**os.environ, "PATH": os.pathsep.join(path)}


def low_power() -> bool:
    """Whether this is a Mac saving its battery, which can double every time."""
    if not shutil.which("pmset"):
        return False
    settings = subprocess.run(["pmset", "-g"], capture_output=True, text=True, check=False).stdout
    return re.search(r"lowpowermode\s+1\b", settings) is not None


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl-C stops it without a traceback.
    runner, *steps = sys.argv[1:]
    stages: list[list[str]] = [[]]
    for step in steps:
        if step == "then":
            stages.append([])
        else:
            stages[-1].append(step)

    env = environment()
    took: dict[str, float] = {}

    def check(step: str) -> tuple[str, bool, str]:
        started = time.monotonic()
        done = subprocess.run(
            shlex.split(f"{runner} {step}"),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
        )
        took[step] = time.monotonic() - started
        return step, done.returncode == 0, done.stdout.rstrip()

    began = time.monotonic()
    width = max(map(len, steps))
    for stage in stages:
        failed = []
        with ThreadPoolExecutor(len(stage)) as pool:
            for finished in as_completed([pool.submit(check, step) for step in stage]):
                step, passed, output = finished.result()
                print(f"{'✓' if passed else '✗'} {step:{width}} {took[step]:5.1f}s", flush=True)
                if not passed:
                    failed.append(step)
                    print(f"{output}\n", flush=True)
        if failed:
            sys.exit(f"✗ Failed: {', '.join(failed)}")

    total = time.monotonic() - began
    print(f"✓ Passed in {total:.0f}s")
    # Nobody waits in front of CI, and its computers are slower.
    if total > LIMIT and not os.environ.get("CI"):
        if low_power():
            print(
                f"⚠ That is over {LIMIT}s, but this Mac is in Low Power Mode, which can double the time. "
                "Measure again without it before changing anything."
            )
            return
        slowest = sorted(took, key=lambda step: took[step], reverse=True)[:3]
        print(
            f"⚠ That is over {LIMIT}s, too long to run after every change. The slowest: "
            f"{', '.join(f'{step} {took[step]:.0f}s' for step in slowest)}. Make them faster, or leave one to check."
        )


if __name__ == "__main__":
    main()
