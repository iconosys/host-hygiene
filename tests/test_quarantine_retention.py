"""Exercise the reclaim API and the configured purge pass on disposable trees."""

import json
import os
import signal
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest
from conftest import OWNER_ROOT_PASS

from host_hygiene import cli, delete, process, proof, run


def _victim(root: Path, name: str) -> proof.Candidate:
    path = root / name
    path.mkdir()
    (path / "data").write_bytes(b"recoverable")
    candidate = proof.bind(proof.Candidate(path, root, "test"))
    assert isinstance(candidate, proof.Candidate)
    return candidate


def _proved(_path):
    return proof.PROVED


def _purge(setup, capsys, *flags):
    assert cli.main(["run", "--pass", "fast", "--config", str(setup.file), *flags]) == 0
    result = json.loads(capsys.readouterr().out)
    return next(row for row in result["classes"] if row["class"] == "quarantine-purge")


def test_default_retention_removes_immediately(setup):
    candidate = _victim(setup.root, "default")

    outcome = delete.reclaim(candidate, _proved, apply=True, retain_seconds=None)

    assert outcome.action == "removed"
    assert not candidate.path.exists()
    assert list((setup.root / delete.QUARANTINE_DIR).iterdir()) == []


@pytest.mark.parametrize("apply", [False, True])
def test_retention_only_moves_after_original_proof(setup, apply):
    candidate = _victim(setup.root, "victim")

    def reprove(path):
        assert path == candidate.path
        return proof.refused("policy", "veto") if apply else proof.PROVED

    outcome = delete.reclaim(candidate, reprove, apply=apply, retain_seconds=60)

    assert outcome.action == ("kept" if apply else "planned")
    assert candidate.path.exists()
    assert not (setup.root / delete.QUARANTINE_DIR).exists()


def test_retained_group_records_both_original_paths(setup):
    members = [_victim(setup.root, name) for name in ("one", "two")]

    outcome = delete.reclaim_group(members, _proved, apply=True, retain_seconds=60)

    assert outcome.action == "quarantined"
    holder = Path(outcome.moved_to)
    entries = json.loads((holder / "retention.json").read_text())["entries"]
    assert [row["original_path"] for row in entries] == [str(m.path) for m in members]
    for member, row in zip(members, entries, strict=True):
        assert not member.path.exists()
        assert (holder / row["name"] / "data").read_bytes() == b"recoverable"


def test_interrupted_retention_is_recoverable_and_never_falls_back_to_legacy_grace(
    setup, monkeypatch, capsys
):
    setup.write(OWNER_ROOT_PASS)
    candidate = _victim(setup.root, "interrupted")

    def interrupted(path):
        if path != candidate.path:
            raise KeyboardInterrupt("interrupted after quarantine move")
        return proof.PROVED

    with pytest.raises(KeyboardInterrupt, match="after quarantine move"):
        delete.reclaim(candidate, interrupted, apply=True, retain_seconds=60)
    [holder] = (setup.root / delete.QUARANTINE_DIR).iterdir()
    record = json.loads((holder / "retention.json").read_text())
    [entry] = record["entries"]
    assert entry["original_path"] == str(candidate.path)
    moved = holder / entry["name"]
    assert (moved / "data").read_bytes() == b"recoverable"

    monkeypatch.setattr(
        run,
        "time",
        types.SimpleNamespace(time=lambda: time.time() + 172800, monotonic=time.monotonic),
    )
    report = _purge(setup, capsys)
    assert report["refused"] == {"age/retention-unknown": 1}
    assert report["purged"] == 0
    assert moved.exists()


@pytest.mark.skipif(sys.platform != "linux", reason="documents the GNU mv restore procedure")
def test_documented_manual_restore_leaves_a_recreated_target_intact(setup):
    candidate = _victim(setup.root, "victim")
    outcome = delete.reclaim(candidate, _proved, apply=True, retain_seconds=60)
    assert outcome.action == "quarantined"
    moved = Path(outcome.moved_to)
    candidate.path.mkdir()
    replacement = candidate.path / "replacement"
    replacement.write_text("keep")

    process.run_command(["mv", "-nT", "--", str(moved), str(candidate.path)], timeout=5)

    assert replacement.read_text() == "keep"
    assert (moved / "data").read_bytes() == b"recoverable"
    recovery = setup.root / "recovery"
    result = process.run_command(["mv", "-nT", "--", str(moved), str(recovery)], timeout=5)
    assert result.returncode == 0
    assert (recovery / "data").read_bytes() == b"recoverable"


@pytest.mark.parametrize("seconds", [60, 2 * 86400])
def test_configured_retention_and_purge(setup, capsys, monkeypatch, seconds):
    setup.write(OWNER_ROOT_PASS)
    candidate = _victim(setup.root, "retained")
    before = time.time()
    proofs = []

    def reprove(path):
        proofs.append(path.resolve())
        return _proved(path)

    outcome = delete.reclaim(candidate, reprove, apply=True, retain_seconds=seconds)

    assert outcome.action == "quarantined"
    assert outcome.bytes_freed == 0
    assert not outcome.reclaimed
    assert not candidate.path.exists()
    moved = Path(outcome.moved_to)
    holder = moved.parent
    assert proofs == [candidate.path.resolve(), moved]
    assert (moved / "data").read_bytes() == b"recoverable"
    record = json.loads((holder / "retention.json").read_text())
    assert before <= record["quarantined_at"] <= time.time()
    assert record["retain_until"] == record["quarantined_at"] + seconds
    assert record["entries"] == [
        {
            "original_path": str(candidate.path),
            "name": moved.name,
            "size_bytes": delete.allocated_bytes((moved / "data").stat()),
        }
    ]

    def set_clock(now):
        monkeypatch.setattr(
            run, "time", types.SimpleNamespace(time=lambda: now, monotonic=time.monotonic)
        )

    set_clock(record["retain_until"] - 1)
    early = _purge(setup, capsys)
    assert early["purged"] == 0
    assert early["refused"] == {"age/within-retention": 1}
    assert moved.exists()

    set_clock(record["retain_until"])
    preview = _purge(setup, capsys, "--dry-run")
    assert preview["would_remove"] == 1
    assert preview["purged"] == 0
    assert moved.exists()

    candidate.path.mkdir()
    (candidate.path / "replacement").write_text("keep")
    purged = _purge(setup, capsys)
    assert purged["purged"] == 1
    assert purged["details"][0]["action"] == "purged"
    assert purged["bytes_freed"] > 0
    assert not holder.exists()
    assert (candidate.path / "replacement").read_text() == "keep"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows may deny moving a live cwd")
@pytest.mark.parametrize("occupied", [False, True])
def test_retention_reproof_veto_uses_exclusive_restore(setup, occupied):
    candidate = _victim(setup.root, "victim")

    def reprove(path):
        if path == candidate.path:
            return proof.PROVED
        if occupied:
            candidate.path.mkdir()
            (candidate.path / "replacement").write_text("keep")
        with subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(15)"],
            cwd=path,
            start_new_session=True,
        ) as child:
            try:
                assert proof.residents(path).state == "resident"
                return proof.refused("residency", "resident")
            finally:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()

    outcome = delete.reclaim(candidate, reprove, apply=True, retain_seconds=60)
    assert outcome.action == "kept"
    if occupied:
        assert outcome.proof.reason == "restore-target-exists"
        assert (candidate.path / "replacement").read_text() == "keep"
        assert (Path(outcome.moved_to) / "data").read_bytes() == b"recoverable"
    else:
        assert outcome.proof.reason == "resident"
        assert (candidate.path / "data").read_bytes() == b"recoverable"
        assert list((setup.root / delete.QUARANTINE_DIR).iterdir()) == []
