import os
import plistlib
import subprocess

import pytest

from host_hygiene import cli, indexer


def _plist(tmp_path, exclusions):
    path = tmp_path / "VolumeConfiguration.plist"
    path.write_bytes(plistlib.dumps({"Exclusions": exclusions, "Keep": 1}))
    return path


def _ok(_argv):
    return subprocess.CompletedProcess(_argv, 0, "", "")


def test_given_profile_overlay_when_loading_then_include_removes_and_exclude_adds(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        '[macos]\nexclude=["/a","/b","/a"]\n[profile.x.macos]\nexclude=["/c"]\ninclude=["/b"]\n'
    )
    assert indexer.load_paths(cfg, "macos", "x") == [os.path.normpath("/a"), os.path.normpath("/c")]


def test_given_unknown_profile_when_loading_then_error(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text("[macos]\nexclude=[]\n")
    with pytest.raises(indexer.IndexerError):
        indexer.load_paths(cfg, "macos", "nope")


def test_given_home_when_expanding_then_tilde_uses_it(tmp_path):
    assert indexer.expand("~/x", tmp_path) == str(tmp_path / "x")


def test_given_missing_path_when_planning_then_skipped_unless_included(tmp_path):
    plist = _plist(tmp_path, [])
    real = str(tmp_path)
    plan = indexer.make_plan("macos", [real, "/no/such/dir"], plist=plist)
    assert plan.to_add == [real] and plan.skipped_missing == ["/no/such/dir"]
    plan = indexer.make_plan("macos", [real, "/no/such/dir"], plist=plist, include_missing=True)
    assert plan.to_add == [real, "/no/such/dir"]


def test_given_plan_when_applied_twice_then_second_is_noop_and_backup_exists(tmp_path):
    plist = _plist(tmp_path, ["/old"])
    wanted = [str(tmp_path)]
    plan = indexer.make_plan("macos", wanted, plist=plist)
    done = indexer.apply_plan(plan, plist=plist, run=_ok, is_root=True)
    assert done["changed"] and plistlib.loads(plist.read_bytes()) == {
        "Exclusions": ["/old", str(tmp_path)],
        "Keep": 1,
    }
    assert list(tmp_path.glob("*.bak"))
    again = indexer.make_plan("macos", wanted, plist=plist)
    assert again.clean and indexer.apply_plan(again, plist=plist, run=_ok, is_root=True) == {
        "changed": False,
        "added": [],
    }


def test_given_not_root_when_applying_then_permission_error_and_file_untouched(tmp_path):
    plist = _plist(tmp_path, [])
    before = plist.read_bytes()
    plan = indexer.make_plan("macos", [str(tmp_path)], plist=plist)
    with pytest.raises(PermissionError):
        indexer.apply_plan(plan, plist=plist, run=_ok, is_root=False)
    assert plist.read_bytes() == before


def test_given_tracker_when_applying_then_gsettings_set_gets_merged_list(tmp_path):
    calls = []

    def run(argv):
        calls.append(list(argv))
        out = "['/old']\n" if argv[1] == "get" else ""
        return subprocess.CompletedProcess(argv, 0, out, "")

    plan = indexer.make_plan("linux", [str(tmp_path)], run=run)
    indexer.apply_plan(plan, run=run)
    assert (
        calls[-1][1] == "set" and repr(str(tmp_path)) in calls[-1][-1] and "/old" in calls[-1][-1]
    )


def test_given_windows_when_planning_then_unsupported():
    with pytest.raises(indexer.IndexerError):
        indexer.make_plan("windows", [])


def test_given_cli_status_when_not_clean_then_exit_one(tmp_path, capsys):
    plist = _plist(tmp_path, [])
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[macos]\nexclude=["{tmp_path.as_posix()}"]\n')
    argv = ["indexer", "status", "-P", "macos", "-c", str(cfg), "--plist", str(plist)]
    assert cli.main(argv) == 1
    assert '"clean": false' in capsys.readouterr().out
