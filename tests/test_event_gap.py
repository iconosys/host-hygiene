"""An exit-style event that lands inside a pass's event_min_gap_seconds of its last success
leaves the walk to that run: a busy host's stream of agent and session exits walks once, and
every skip is recorded. Timer runs and pressure events always walk."""

from __future__ import annotations

import json
import time

from conftest import cli_json, run_cli

GAP_PASS = """
[[class]]
name = "scratch"
kind = "owner-root"
roots = ["tmp"]
grace_seconds = 0

[[pass]]
name = "fast"
classes = ["scratch"]
every_seconds = 300
on = ["agent-end", "session-end", "memory-pressure"]
event_min_gap_seconds = {gap}
"""


def _history(setup) -> list[dict]:
    path = setup.state / "history" / "pass-fast.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _walks(setup) -> int:
    return sum(1 for row in _history(setup) if row["outcome"] == "completed")


def _event(capsys, setup, kind: str, index: int) -> dict:
    code, value = cli_json(
        capsys,
        "event",
        kind,
        "--path",
        str(setup.tmp_path / "exit" / str(index)),
        "--config",
        str(setup.file),
    )
    assert code == 0
    return value


def test_given_a_burst_of_exit_events_inside_the_gap_when_they_run_then_the_pass_walks_once(
    setup, capsys
):
    setup.write(GAP_PASS.format(gap=300))

    outcomes = [
        _event(capsys, setup, kind, index)["passes"][0]["outcome"]
        for index, kind in enumerate(["agent-end", "session-end"] * 3)
    ]

    assert _walks(setup) == 1
    assert outcomes == ["completed"] + ["skipped-recent"] * 5
    skipped = [row for row in _history(setup) if row["outcome"] == "skipped-recent"]
    assert len(skipped) == 5
    assert all("inside the 300s event gap" in row["reason"] for row in skipped)


def test_given_the_gap_has_elapsed_when_an_exit_event_runs_then_the_pass_walks_again(setup, capsys):
    setup.write(GAP_PASS.format(gap=1))
    _event(capsys, setup, "agent-end", 0)

    time.sleep(1.2)
    value = _event(capsys, setup, "agent-end", 1)

    assert value["passes"][0]["outcome"] == "completed"
    assert _walks(setup) == 2


def test_given_a_fresh_success_when_memory_pressure_or_the_timer_runs_then_both_still_walk(
    setup, capsys
):
    setup.write(GAP_PASS.format(gap=300))
    _event(capsys, setup, "agent-end", 0)

    pressure = _event(capsys, setup, "memory-pressure", 1)
    code, _, _ = run_cli(capsys, "run", "--pass", "fast", "--config", str(setup.file))

    assert pressure["passes"][0]["outcome"] == "completed"
    assert code == 0
    assert _walks(setup) == 3


def test_given_no_gap_configured_when_exit_events_repeat_then_every_one_walks(setup, capsys):
    setup.write(GAP_PASS.replace("event_min_gap_seconds = {gap}\n", ""))

    for index in range(3):
        _event(capsys, setup, "agent-end", index)

    assert _walks(setup) == 3
