"""A dry run's detail rows carry each entry's measured size, every keep names the proof or
the limit that stopped it, and an entry the config excludes is listed with the line that
excludes it. Driven through the `run --dry-run` CLI on every OS the CI matrix runs."""

from __future__ import annotations

import errno
import os
import time

import pytest
from conftest import cli_json, run_cli

from host_hygiene import proof

AGE_PASS = """
[[class]]
name = "residue"
kind = "age-residue"
roots = ["tmp"]
match = ["tmp*"]
exclude = ["tmpkeep*"]
min_age_seconds = 600
require = ["not-resident", "no-flock", "visible"]

[[pass]]
name = "fast"
classes = ["residue"]
every_seconds = 300
"""

BIG_BYTES = 256 * 1024


def _age(top, seconds: float = 7200) -> None:
    then = time.time() - seconds
    for path in [*top.rglob("*"), top]:
        if os.utime in os.supports_follow_symlinks:
            os.utime(path, (then, then), follow_symlinks=False)
        else:
            os.utime(path, (then, then))


def _tree(top, files: int = 1, size: int = 1):
    (top / "sub").mkdir(parents=True)
    for index in range(files):
        (top / "sub" / f"f{index}").write_bytes(b"x" * size)
    _age(top)
    return top


def _dry_run(capsys, setup) -> dict:
    code, result = cli_json(
        capsys, "run", "--pass", "fast", "--dry-run", "--config", str(setup.file)
    )
    assert code == 0, result
    return result["classes"][0]


def _rows(report: dict) -> dict[str, dict]:
    return {os.path.basename(row["target"]): row for row in report["details"]}


def test_given_old_and_young_entries_when_a_dry_run_runs_then_each_row_carries_its_size(
    setup, capsys
):
    setup.write(AGE_PASS)
    _tree(setup.root / "tmpold", size=BIG_BYTES)
    young = _tree(setup.root / "tmpyoung", size=10)
    _age(young, seconds=0)

    rows = _rows(_dry_run(capsys, setup))

    assert rows["tmpold"]["action"] == "planned"
    assert rows["tmpold"]["size_bytes"] >= BIG_BYTES
    assert rows["tmpold"]["size_partial"] is False
    assert (rows["tmpyoung"]["stage"], rows["tmpyoung"]["reason"]) == ("age", "too-young")
    assert 0 <= rows["tmpyoung"]["size_bytes"] < BIG_BYTES
    assert rows["tmpyoung"]["size_partial"] is False


def test_given_a_size_walk_budget_that_runs_out_when_a_dry_run_runs_then_the_row_is_partial(
    setup, capsys, monkeypatch
):
    """Each listing outlasts the 1 us budget by more than a coarse clock tick (Windows)."""
    from host_hygiene import classes

    real_listing = classes.listing

    def slow_listing(directory, deadline):
        found = real_listing(directory, deadline)
        time.sleep(0.05)
        return found

    monkeypatch.setattr(classes, "listing", slow_listing)
    setup.write(AGE_PASS, package="dry_run_size_seconds = 0.000001")
    _tree(setup.root / "tmpold", files=50)

    rows = _rows(_dry_run(capsys, setup))

    assert rows["tmpold"]["size_partial"] is True
    assert isinstance(rows["tmpold"]["size_bytes"], int)


SIZE_CLASS = """
[[class]]
name = "{name}"
kind = "age-residue"
roots = ["tmp"]
match = {match}
min_age_seconds = 600
require = ["not-resident", "no-flock", "visible"]
"""

SIZE_PASSES = {
    "two-classes": (
        SIZE_CLASS.format(name="first", match='["big*"]')
        + SIZE_CLASS.format(name="second", match='["small*"]')
        + '\n[[pass]]\nname = "fast"\nclasses = ["first", "second"]\nevery_seconds = 300\n'
    ),
    "one-class": (
        SIZE_CLASS.format(name="first", match='["*tree"]')
        + '\n[[pass]]\nname = "fast"\nclasses = ["first"]\nevery_seconds = 300\n'
    ),
}


@pytest.mark.parametrize("layout", sorted(SIZE_PASSES))
def test_given_a_large_tree_sized_first_when_a_dry_run_runs_then_a_later_small_row_is_sized(
    setup, capsys, monkeypatch, layout
):
    """The large tree is sized before the small one, by an earlier class or as an earlier row
    of the same class. Only size-walk listings are slow (50 ms each, past a coarse clock
    tick): the large tree needs 5 s against a 2 s budget, the small one two listings."""
    from host_hygiene import classes

    real_listing, real_tree_size = classes.listing, classes.tree_size
    sizing = [False]

    def slow_listing(directory, deadline):
        found = real_listing(directory, deadline)
        if sizing[0]:
            time.sleep(0.05)
        return found

    def flagged_tree_size(path, deadline):
        sizing[0] = True
        try:
            return real_tree_size(path, deadline)
        finally:
            sizing[0] = False

    monkeypatch.setattr(classes, "listing", slow_listing)
    monkeypatch.setattr(classes, "tree_size", flagged_tree_size)
    setup.write(SIZE_PASSES[layout], package="dry_run_size_seconds = 2")
    big = setup.root / "bigtree"
    for index in range(100):
        (big / f"d{index}").mkdir(parents=True)
    _age(big)
    _tree(setup.root / "smalltree", size=10)

    code, result = cli_json(
        capsys, "run", "--pass", "fast", "--dry-run", "--config", str(setup.file)
    )

    assert code == 0, result
    rows = [row for report in result["classes"] for row in report["details"]]
    names = [os.path.basename(row["target"]) for row in rows]
    assert names.index("bigtree") < names.index("smalltree")
    big_row, small_row = rows[names.index("bigtree")], rows[names.index("smalltree")]
    assert big_row["size_partial"] is True
    assert small_row["size_partial"] is False
    assert small_row["size_bytes"] >= 10


SLOW_SCAN_PASS = (
    SIZE_CLASS.format(name="first", match='["first*"]')
    + SIZE_CLASS.format(name="slow", match='["slow*"]')
    + SIZE_CLASS.format(name="last", match='["last*"]')
    + '\n[[pass]]\nname = "fast"\nclasses = ["first", "slow", "last"]\nevery_seconds = 300\n'
)


def test_given_a_slow_scan_after_a_size_walk_when_a_dry_run_runs_then_the_last_class_is_sized(
    setup, capsys, monkeypatch
):
    """The middle class's scan takes 5 s on a shifted clock against a 2 s size budget. Only
    size walks count against that budget, so the last class's row is still fully sized."""
    from host_hygiene import run

    real_monotonic, real_age_class = time.monotonic, run._age_class
    offset = [0.0]

    def slow_age_class(engine, ctx, report, *args, **kwargs):
        found = real_age_class(engine, ctx, report, *args, **kwargs)
        if report.name == "slow":
            offset[0] += 5.0
        return found

    monkeypatch.setattr(time, "monotonic", lambda: real_monotonic() + offset[0])
    monkeypatch.setattr(run, "_age_class", slow_age_class)
    setup.write(SLOW_SCAN_PASS, package="dry_run_size_seconds = 2")
    _tree(setup.root / "firsttree", size=10)
    _tree(setup.root / "lasttree", size=10)

    code, result = cli_json(
        capsys, "run", "--pass", "fast", "--dry-run", "--config", str(setup.file)
    )

    assert code == 0, result
    assert offset[0] == 5.0
    rows = {
        os.path.basename(row["target"]): row
        for report in result["classes"]
        for row in report["details"]
    }
    assert rows["lasttree"]["size_partial"] is False
    assert rows["lasttree"]["size_bytes"] >= 10


def test_given_a_real_plan_only_run_when_it_runs_then_rows_carry_no_size(setup, capsys):
    setup.write(AGE_PASS, apply=False)
    _tree(setup.root / "tmpold")

    code, result = cli_json(capsys, "run", "--pass", "fast", "--config", str(setup.file))

    assert code == 0, result
    row = _rows(result["classes"][0])["tmpold"]
    assert row["action"] == "planned"
    assert "size_bytes" not in row and "size_partial" not in row


def test_given_a_tree_over_the_manifest_limit_when_dry_runs_repeat_then_the_keep_names_the_limit(
    setup, capsys
):
    setup.write(AGE_PASS, package="manifest_limit = 10")
    _tree(setup.root / "tmpbig", files=30)

    first = _rows(_dry_run(capsys, setup))["tmpbig"]
    second = _rows(_dry_run(capsys, setup))["tmpbig"]

    for row in (first, second):
        assert (row["stage"], row["reason"]) == ("manifest", "over-limit")
        assert row["detail"] == "more than manifest_limit = 10 entries"
        assert row["size_bytes"] > 0


def test_given_a_tree_over_the_flock_file_limit_when_dry_runs_repeat_then_the_keep_names_the_limit(
    setup, capsys, monkeypatch
):
    monkeypatch.setattr(proof, "FLOCK_FILE_LIMIT", 10)
    setup.write(AGE_PASS)
    _tree(setup.root / "tmpbig", files=30)

    first = _rows(_dry_run(capsys, setup))["tmpbig"]
    second = _rows(_dry_run(capsys, setup))["tmpbig"]

    for row in (first, second):
        assert (row["stage"], row["reason"]) == ("flock", "over-limit")
        assert row["detail"] == "more than 10 files, the flock probe's file limit"


def test_given_a_directory_whose_listing_is_denied_when_a_dry_run_runs_then_the_keep_names_it(
    setup, capsys, monkeypatch
):
    setup.write(AGE_PASS)
    top = _tree(setup.root / "tmpdenied", files=3)
    denied = str(top / "sub")
    real = os.scandir

    def scandir(path="."):
        if os.fspath(path) == denied:
            raise PermissionError(errno.EACCES, "Permission denied", denied)
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)

    row = _rows(_dry_run(capsys, setup))["tmpdenied"]

    assert (row["stage"], row["reason"]) == ("manifest", "unknown")
    assert row["detail"] == f"scandir EACCES: {denied}"


@pytest.mark.skipif(
    not hasattr(os, "getuid") or os.getuid() == 0,
    reason="POSIX modes as a non-root user: Windows has no mode bits and root ignores them",
)
def test_given_a_nested_mode_000_directory_when_a_dry_run_runs_then_the_keep_names_it(
    setup, capsys
):
    setup.write(AGE_PASS)
    top = _tree(setup.root / "tmplocked", files=3)
    locked = top / "sub" / "quarantine" / "0"
    locked.mkdir(parents=True)
    _age(top)
    os.chmod(locked, 0o000)
    try:
        report = _dry_run(capsys, setup)
    finally:
        os.chmod(locked, 0o700)

    row = _rows(report)["tmplocked"]
    assert report["refused"] == {"manifest/unknown": 1}
    assert row["detail"] == f"scandir EACCES: {locked}"
    assert row["size_partial"] is True


def test_given_an_entry_the_config_excludes_when_a_dry_run_runs_then_it_is_listed_with_its_line(
    setup, capsys
):
    setup.write(AGE_PASS)
    _tree(setup.root / "tmpkeep-state", size=10)
    _tree(setup.root / "tmpold")
    line = next(
        number
        for number, text in enumerate(setup.file.read_text(encoding="utf-8").splitlines(), 1)
        if text.startswith("exclude = ")
    )

    report = _dry_run(capsys, setup)

    row = _rows(report)["tmpkeep-state"]
    assert (row["action"], row["stage"], row["reason"]) == ("kept", "config", "excluded")
    assert row["detail"] == (f'exclude = "tmpkeep*" in [[class]] residue ({setup.file}:{line})')
    assert row["size_partial"] is False
    assert report["refused"] == {}
    assert report["would_remove"] == 1


SHARED_PATTERN_PASS = """
[[class]]
name = "residue"
kind = "age-residue"
roots = ["tmp"]
match = ["tmp*", "keep*"]
exclude = [
  "other*",
  "keep*",
]
min_age_seconds = 600
require = ["not-resident", "no-flock", "visible"]

[[pass]]
name = "fast"
classes = ["residue"]
every_seconds = 300
"""


def test_given_a_pattern_in_match_and_exclude_when_a_dry_run_runs_then_the_exclude_line_is_named(
    setup, capsys
):
    setup.write(SHARED_PATTERN_PASS)
    _tree(setup.root / "keep-state")
    lines = setup.file.read_text(encoding="utf-8").splitlines()
    line = next(n for n, text in enumerate(lines, 1) if text.strip() == '"keep*",')

    row = _rows(_dry_run(capsys, setup))["keep-state"]

    assert row["detail"] == f'exclude = "keep*" in [[class]] residue ({setup.file}:{line})'


def test_given_a_class_with_a_full_detail_list_when_a_dry_run_runs_then_excluded_rows_still_appear(
    setup, capsys
):
    setup.write(AGE_PASS)
    for index in range(30):
        (setup.root / f"tmp{index:02d}").mkdir()
    _tree(setup.root / "tmpkeep-state")

    report = _dry_run(capsys, setup)

    row = _rows(report)["tmpkeep-state"]
    assert report["refused"] == {"age/too-young": 30}
    assert (row["stage"], row["reason"]) == ("config", "excluded")


@pytest.mark.parametrize("value", ["0", "-1", "true", '"30"', "nan", "inf"])
def test_given_an_invalid_dry_run_size_budget_when_the_config_is_checked_then_it_is_refused(
    setup, capsys, value
):
    setup.write(AGE_PASS, package=f"dry_run_size_seconds = {value}")

    code, out, err = run_cli(capsys, "config", "check", "--config", str(setup.file))

    assert code == 2
    assert "dry_run_size_seconds must be a finite number > 0" in out + err
