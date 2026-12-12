"""A dead owner root nested in a live root, over a tree-size limit, is reclaimed in chunks
like a top-level one, while the live root and its own files stay."""

from __future__ import annotations

import os
import time
from pathlib import Path

from host_hygiene import owner
from host_hygiene.run import run_pass

LIMIT = 20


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


def _report(result) -> dict:
    (report,) = [row for row in result.classes if row["class"] == "scratch"]
    return report


def test_given_dead_nested_roots_in_a_live_root_beside_a_dead_top_root_when_passes_run_then_all_dead_roots_are_chunked(
    setup, children
):
    grace = 0.5
    _write(setup, grace=grace)
    live = children.start()
    parent = owner.create_root(setup.root, label="session", pid=live.pid, producer="test")
    _fill(parent / "own", 2)
    owners = []
    nested = []
    for name in ("cx-a", "cx-b"):
        path = parent / name
        for index in range(4):
            _fill(path / f"part{index}", 9)
        process = children.start()
        owner.write_record(path, pid=process.pid, label=name, producer="test")
        owners.append(process)
        nested.append(path)
    top_owner = children.start()
    top = owner.create_root(setup.root, label="top", pid=top_owner.pid, producer="test")
    for index in range(4):
        _fill(top / f"part{index}", 9)
    owners.append(top_owner)

    first = _report(run_pass(setup.load(), "fast"))
    assert first["refused"].get("manifest/over-limit", 0) >= 3, first

    for process in owners:
        children.stop(process)
    reports = []
    for _ in range(8):
        reports.append(_report(run_pass(setup.load(), "fast")))
        if not any(path.exists() for path in [*nested, top]):
            break
        time.sleep(grace)

    assert not any(path.exists() for path in nested), reports
    assert not top.exists(), reports
    assert owner.read_record(parent).pid == live.pid
    assert sorted(os.listdir(parent / "own")) == ["f000", "f001"]
