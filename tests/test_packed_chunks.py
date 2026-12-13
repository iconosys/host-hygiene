"""A dead owner root over a tree-size limit is chunked in groups of sibling paths, each group
of at most ``chunk_entries`` entries by count, proved and reclaimed as one unit that fails
closed: one member that fails a proof or a move keeps every member of its group."""

from __future__ import annotations

import errno
import os
import sys
import time
from pathlib import Path

import pytest
from conftest import TIME_SCALE, dead_owner_root

from host_hygiene import classes, delete, owner
from host_hygiene.run import run_pass

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX symlinks")
CHUNK = 30
PARTS = [f"p{index:02d}" for index in range(10)]
GROUPS = [PARTS[0:3], PARTS[3:6], PARTS[6:9], PARTS[9:]]


def _write(setup, *, chunk: int = CHUNK, limit: int = 50, grace: float = 0) -> None:
    setup.write(
        f"""
    [[class]]
    name = "scratch"
    kind = "owner-root"
    roots = ["tmp"]
    grace_seconds = {grace}
    chunk_entries = {chunk}

    [[pass]]
    name = "fast"
    classes = ["scratch"]
    every_seconds = 300
    time_budget_seconds = 300
    """,
        package=f"manifest_limit = {limit}",
    )


def _fill(directory: Path, files: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for index in range(files):
        (directory / f"f{index:03d}").write_text("x")
    return directory


def _entries(path: Path) -> int:
    return 1 + sum(len(dirs) + len(files) for _, dirs, files in os.walk(path))


def _report(result) -> dict:
    (report,) = [row for row in result.classes if row["class"] == "scratch"]
    return report


def _removed(report: dict) -> list[dict]:
    return [row for row in report["details"] if row["action"] == "removed"]


def _parts_root(setup, children) -> Path:
    root, owner_process = dead_owner_root(setup, children)
    for name in PARTS:
        _fill(root / name, 9)
    children.stop(owner_process)
    return root


def _left(root: Path) -> list[str]:
    return sorted(name for name in os.listdir(root) if name != owner.OWNER_FILE)


def _all_files(root: Path, names: list[str]) -> bool:
    return all(sorted(os.listdir(root / name)) == [f"f{i:03d}" for i in range(9)] for name in names)


def test_given_a_dead_root_of_many_small_siblings_when_passes_run_then_groups_clear_it_quickly(
    setup, children
):
    chunk = 100
    _write(setup, chunk=chunk, limit=500)
    root, owner_process = dead_owner_root(setup, children)
    for index in range(40):
        _fill(root / f"d{index:02d}", 49)
    for index in range(200):
        (root / f"loose{index:03d}").write_text("x")
    children.stop(owner_process)
    entries = _entries(root)
    assert entries > 2000

    reports = []
    for _ in range(4):
        reports.append(_report(run_pass(setup.load(), "fast")))
        if not root.exists():
            break

    assert not root.exists(), reports[-1]
    assert len(reports) <= 3
    rows = [row for report in reports for row in report.get("chunked", [])]
    chunks = sum(row["chunks_reclaimed"] + row["chunks_kept"] for row in rows)
    assert 0 < chunks <= entries // 50, rows
    removed = [row for report in reports for row in _removed(report)]
    assert all(row["inodes"] <= chunk for row in removed)
    assert sum(1 for row in removed if row["inodes"] == chunk) >= 20


def test_given_siblings_of_mixed_sizes_when_packed_then_no_group_exceeds_chunk_entries_by_count(
    setup, children
):
    _write(setup, chunk=CHUNK)
    root, owner_process = dead_owner_root(setup, children)
    sizes = {"a": 19, "b": 14, "c": 9, "d": 4, "e": 29, "f": 0}
    for name, files in sizes.items():
        _fill(root / name, files)
    (root / "g").write_text("x")
    children.stop(owner_process)

    first = _report(run_pass(setup.load(), "fast"))

    counts = [row["inodes"] for row in _removed(first)]
    assert counts == [20, 30, 30, 2], first["details"]
    assert all(count <= CHUNK for count in counts)
    assert first["chunked"][0]["chunks_reclaimed"] == 4
    assert _left(root) == []


def test_given_one_member_with_an_open_file_when_packed_then_its_whole_group_stays(setup, children):
    _write(setup)
    root = _parts_root(setup, children)
    holder = children.start("--open", str(root / "p04" / "f003"))

    first = _report(run_pass(setup.load(), "fast"))

    assert first["refused"] == {"residency/resident": 1}
    assert _left(root) == GROUPS[1]
    assert _all_files(root, GROUPS[1])
    assert first["chunked"][0]["chunks_reclaimed"] == 3
    assert first["chunked"][0]["chunks_kept"] == 1
    children.stop(holder)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock")
def test_given_one_member_with_a_flock_holder_when_packed_then_its_whole_group_stays(
    setup, children, monkeypatch
):
    _write(setup)
    root = _parts_root(setup, children)
    locked = root / "p07" / "f005"
    children.start("--flock", str(locked))
    real = classes.ResidencySnapshot.residents

    def lock_only(self, path):
        found = real(self, path)
        if found.state == "resident" and os.fspath(path).startswith(os.fspath(root)):
            return type(found)("none")
        return found

    monkeypatch.setattr(classes.ResidencySnapshot, "residents", lock_only)

    first = _report(run_pass(setup.load(), "fast"))

    assert first["refused"] == {"flock/held": 1}
    assert _left(root) == GROUPS[2]
    assert _all_files(root, GROUPS[2])


def test_given_one_member_with_a_file_within_grace_when_packed_then_its_whole_group_stays(
    setup, children
):
    grace = 1.0 * TIME_SCALE
    _write(setup, grace=grace)
    root = _parts_root(setup, children)
    old = time.time() - 3600
    for directory, dirs, files in os.walk(root):
        for name in dirs + files:
            os.utime(os.path.join(directory, name), (old, old))
    marked = _report(run_pass(setup.load(), "fast"))
    assert "chunked" not in marked
    time.sleep(grace + 0.2)
    (root / "p01" / "f008").write_text("new")

    chunked = _report(run_pass(setup.load(), "fast"))

    assert chunked["refused"] == {"age/within-grace": 1}
    assert _left(root) == GROUPS[0]
    assert _all_files(root, GROUPS[0])


def _fail_move_of(monkeypatch, name: str, *, back: bool) -> list[str]:
    moved: list[str] = []
    for tree in (delete._FdTree, delete._PathTree):
        real = tree.move_into

        def move_into(self, src, src_name, expected, pin, dst, exclusive=False, real=real):
            if exclusive and not back:
                raise delete._Changed("restore-target-exists")
            if not exclusive and src_name == name:
                raise PermissionError(errno.EACCES, "denied")
            real(self, src, src_name, expected, pin, dst, exclusive=exclusive)
            if not exclusive:
                moved.append(src_name)

        monkeypatch.setattr(tree, "move_into", move_into)
    return moved


def test_given_one_member_whose_move_fails_when_reclaimed_then_the_moved_members_come_back(
    setup, children, monkeypatch
):
    _write(setup)
    root = _parts_root(setup, children)
    moved = _fail_move_of(monkeypatch, "p05", back=True)

    first = _report(run_pass(setup.load(), "fast"))

    assert {"p03", "p04"} <= set(moved)
    assert first["refused"] == {f"quarantine/{delete.RENAME_DENIED}": 1}
    assert _left(root) == GROUPS[1]
    assert _all_files(root, GROUPS[1])
    quarantine = setup.root / delete.QUARANTINE_DIR
    assert not quarantine.exists() or os.listdir(quarantine) == []


def test_given_a_failed_member_move_and_a_failed_move_back_then_the_group_is_left_in_quarantine(
    setup, children, monkeypatch
):
    _write(setup)
    root = _parts_root(setup, children)
    _fail_move_of(monkeypatch, "p05", back=False)

    first = _report(run_pass(setup.load(), "fast"))

    assert first["refused"] == {"identity/restore-target-exists": 1}
    assert _left(root) == ["p05"]
    (row,) = [row for row in first["details"] if row["action"] == "kept"]
    holder = Path(row["moved_to"]).parent
    held = [Path(holder, name) for name in os.listdir(holder)]
    assert sorted(len(os.listdir(path)) for path in held) == [9, 9]
    assert _all_files(root, ["p05"])


def test_given_a_group_whose_reproof_in_quarantine_fails_then_every_member_is_moved_back(
    setup, children, monkeypatch
):
    _write(setup)
    root = _parts_root(setup, children)
    real = classes.OwnerRootChunks.prove

    def refuse_second_group(self, members, ctx, *, paths=None, snapshot=None):
        if paths is not None and [m.path.name for m in members] == GROUPS[1]:
            return classes.refused("residency", "resident")
        return real(self, members, ctx, paths=paths, snapshot=snapshot)

    monkeypatch.setattr(classes.OwnerRootChunks, "prove", refuse_second_group)

    first = _report(run_pass(setup.load(), "fast"))

    assert first["refused"] == {"residency/resident": 1}
    assert _left(root) == GROUPS[1]
    assert _all_files(root, GROUPS[1])


@POSIX
def test_given_symlinks_among_many_siblings_when_passes_run_then_the_root_still_clears(
    setup, children
):
    _write(setup, chunk=20, limit=20)
    root, owner_process = dead_owner_root(setup, children)
    wide = _fill(root / "wide", 60)
    for index in (5, 25, 45):
        os.symlink(setup.tmp_path / "elsewhere", wide / f"f{index:03d}-link")
    children.stop(owner_process)

    for _ in range(6):
        run_pass(setup.load(), "fast")
        if not root.exists():
            break

    assert not root.exists()


@POSIX
def test_given_test_dirs_beside_their_current_links_when_passes_run_then_no_link_is_its_own_chunk(
    setup, children
):
    _write(setup, chunk=20, limit=20)
    root, owner_process = dead_owner_root(setup, children)
    target = setup.tmp_path / "elsewhere"
    target.mkdir()
    (target / "keep.txt").write_text("keep")
    basetemp = root / "pytest-1"
    for index in range(12):
        _fill(basetemp / f"test_case_{index:02d}0", 3)
        os.symlink(target, basetemp / f"test_case_{index:02d}current", target_is_directory=True)
    children.stop(owner_process)

    reports = []
    for _ in range(4):
        reports.append(_report(run_pass(setup.load(), "fast")))
        if not root.exists():
            break

    assert not root.exists()
    assert (target / "keep.txt").read_text() == "keep"
    assert [report["refused"] for report in reports if report["refused"]] == []
