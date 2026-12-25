import sys
from pathlib import Path

import pytest

from lint_repo import run_checks

# Passes only while the other one is running too.
MEET = "'touch {mine}; for _ in $(seq 100); do test -e {other} && exit; sleep 0.05; done; exit 1'"


@pytest.fixture(autouse=True)
def in_a_folder_of_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CI", raising=False)


def run(monkeypatch: pytest.MonkeyPatch, *steps: str) -> str | int | None:
    """What it exits with: nothing when every step passed."""
    monkeypatch.setattr(sys, "argv", ["run-checks", "sh -c", *steps])
    try:
        run_checks.main()
    except SystemExit as stopped:
        return stopped.code
    return None


def test_shows_only_the_output_of_what_failed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    failed = run(monkeypatch, "'echo fine'", "'echo broken; exit 3'", "'sleep 0.5; echo broken too >&2; exit 1'")
    assert failed == "✗ Failed: 'echo broken; exit 3', 'sleep 0.5; echo broken too >&2; exit 1'"
    lines = capsys.readouterr().out.splitlines()
    assert "broken" in lines
    assert "broken too" in lines
    assert "fine" not in lines


def test_runs_a_stage_at_the_same_time(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(monkeypatch, MEET.format(mine="a", other="b"), MEET.format(mine="b", other="a")) is None
    assert "✓ Passed in" in capsys.readouterr().out


def test_runs_what_follows_then_only_once_the_rest_has_passed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert run(monkeypatch, "'touch first'", "then", "'test -e first'") is None
    assert run(monkeypatch, "'exit 1'", "then", "'touch second'")
    assert not (tmp_path / "second").exists()


@pytest.mark.parametrize(
    ("limit", "ci", "low_power", "warning"),
    [
        (30, "", False, None),
        (-1, "true", False, None),
        (-1, "", False, "The slowest: 'sleep 0.2' 0s, 'exit 0' 0s."),
        (-1, "", True, "this Mac is in Low Power Mode"),
    ],
)
def test_warns_when_it_took_too_long(
    limit: int,
    ci: str,
    low_power: bool,
    warning: str | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(run_checks, "LIMIT", limit)
    monkeypatch.setattr(run_checks, "low_power", lambda: low_power)
    monkeypatch.setenv("CI", ci)
    assert run(monkeypatch, "'exit 0'", "'sleep 0.2'") is None
    after = capsys.readouterr().out.partition("✓ Passed in ")[2]
    assert warning in after if warning else "⚠" not in after


@pytest.mark.parametrize(("setting", "is_on"), [(" lowpowermode         1", True), (" lowpowermode         0", False)])
def test_asks_the_mac_whether_it_saves_power(
    setting: str, is_on: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pmset = tmp_path / "pmset"
    pmset.write_text(f"#!/bin/sh\necho ' sleep 1'\necho '{setting}'\n")
    pmset.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert run_checks.low_power() is is_on


def test_leaves_its_own_tools_out_of_the_path(monkeypatch: pytest.MonkeyPatch) -> None:
    own = Path(sys.executable).parent
    monkeypatch.setenv("PATH", f"{own}:/usr/bin:/bin")
    assert run(monkeypatch, "'command -v lint-repo'")
    assert run(monkeypatch, "'command -v env'") is None
