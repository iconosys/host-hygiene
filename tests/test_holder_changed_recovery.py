"""Report the surviving location if a holder moves during final verification."""

import os
from pathlib import Path

from test_delete import PROVED, _bound, _fd_tree_only, _holder_dir, _outside, _tree

from host_hygiene import delete


def test_moved_holder_is_reported_when_final_verification_detects_change(tmp_path, monkeypatch):
    _fd_tree_only()
    root = tmp_path / "root"
    root.mkdir()
    victim = _tree(root)
    stolen = _outside(tmp_path) / "stolen"
    original = delete._verify
    called = False

    def move_and_change(*args):
        nonlocal called
        if not called:
            called = True
            _holder_dir(root).rename(stolen)
            (next(stolen.iterdir()) / "new.txt").write_text("retained")
        return original(*args)

    monkeypatch.setattr(delete, "_verify", move_and_change)
    outcome = delete.reclaim(_bound(victim, root), lambda _: PROVED, apply=True)
    assert outcome.action == "kept"
    assert outcome.moved_to is not None
    location = Path(outcome.moved_to)
    assert os.path.realpath(location.parent) == os.path.realpath(stolen)
    assert (location / "new.txt").read_text() == "retained"
