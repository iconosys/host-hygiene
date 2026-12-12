"""A dead owner root nested in a live root, over a tree-size limit, is reclaimed in chunks
like a top-level one, while the live root and its own files stay."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from host_hygiene import owner
from host_hygiene.run import run_pass

LIMIT = 20
TICK_GAP_SECONDS = 0.05
INIT_NAMESPACE_HOST = pytest.mark.skipif(
    not sys.platform.startswith("linux")
    or owner.pid_namespace() != owner.INIT_PID_NS
    or not owner._proc_hides_nothing(),
    reason="the legacy-record scan needs the init pid namespace and an unhidden /proc",
)


def _write(setup, *, grace: float) -> None:
    setup.write(
        f"""
    [[class]]
    name = "scratch"
    kind = "owner-root"
    roots = ["tmp"]
    grace_seconds = {grace}
    nested_depth = 64

    [[pass]]
    name = "fast"
    classes = ["scratch"]
    every_seconds = 300
    time_budget_seconds = 300
    """,
        package=f"manifest_limit = {LIMIT}",
    )


def _fill(directory: Path, files: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for index in range(files):
        (directory / f"f{index:03d}").write_text("x")
    return directory


def _drop_pid_ns(root: Path) -> None:
    path = root / owner.OWNER_FILE
    value = json.loads(path.read_text(encoding="utf-8"))
    value.pop("pid_ns", None)
    path.write_text(json.dumps(value), encoding="utf-8")


def _start(children):
    process = children.start()
    time.sleep(TICK_GAP_SECONDS)
    return process


def _nested_shape(setup, children, *, legacy: bool):
    live = _start(children)
    parent = owner.create_root(setup.root, label="session", pid=live.pid, producer="test")
    _fill(parent / "own", 2)
    owners = []
    nested = []
    for name in ("cx-a", "cx-b"):
        path = parent / name
        for index in range(4):
            _fill(path / f"part{index}", 9)
        process = _start(children)
        owner.write_record(path, pid=process.pid, label=name, producer="test")
        if legacy:
            _drop_pid_ns(path)
        owners.append(process)
        nested.append(path)
    top_owner = _start(children)
    top = owner.create_root(setup.root, label="top", pid=top_owner.pid, producer="test")
    for index in range(4):
        _fill(top / f"part{index}", 9)
    owners.append(top_owner)
    return live, parent, nested, top, owners


def _report(result) -> dict:
    (report,) = [row for row in result.classes if row["class"] == "scratch"]
    return report


@pytest.mark.parametrize("legacy", [False, pytest.param(True, marks=INIT_NAMESPACE_HOST)])
def test_given_dead_nested_and_top_roots_over_the_limit_when_passes_run_then_all_are_chunked(
    setup, children, legacy
):
    grace = 0.5
    _write(setup, grace=grace)
    live, parent, nested, top, owners = _nested_shape(setup, children, legacy=legacy)

    first = _report(run_pass(setup.load(), "fast"))
    refused = first["refused"]
    assert refused.get("manifest/over-limit", 0) + refused.get("owner/unknown", 0) >= 3, first

    for process in owners:
        children.stop(process)
    reports = []
    for _ in range(8):
        reports.append(_report(run_pass(setup.load(), "fast")))
        if not any(path.exists() for path in [*nested, top]):
            break
        time.sleep(grace)

    assert not any(path.exists() for path in nested), [r["refused"] for r in reports]
    assert not top.exists(), reports
    assert owner.read_record(parent).pid == live.pid
    assert sorted(os.listdir(parent / "own")) == ["f000", "f001"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux pid namespaces")
def test_given_legacy_nested_roots_not_proved_dead_when_a_pass_runs_then_rows_say_owner_unknown(
    setup, children, monkeypatch
):
    _write(setup, grace=0)
    _, _, nested, _, owners = _nested_shape(setup, children, legacy=True)
    for process in owners:
        children.stop(process)
    monkeypatch.setattr(owner, "INIT_PID_NS", "pid:[1]")

    report = _report(run_pass(setup.load(), "fast"))

    assert all(path.exists() for path in nested)
    assert report["refused"].get("owner/unknown") == 2, report
    assert report["refused"].get("manifest/over-limit") == 1, report
