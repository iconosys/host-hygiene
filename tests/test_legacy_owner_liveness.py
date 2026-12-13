"""An owner record written before pid_ns existed is proved dead only by evidence that does not
depend on the pid namespace; every other case stays unknown."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from host_hygiene import owner

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux procfs")

BOOT = "7015234c-5fb1-4c17-b870-e5e379e466c1"
TOKEN = 50_000
OWNER_PID = 754970
CLEAN_MOUNT = "rw,nosuid,nodev,noexec,relatime shared:5 - proc proc rw"


class FakeProc:
    def __init__(self, root: Path, monkeypatch) -> None:
        self.root = root
        self.btime = time.time() - 1000
        (root / "self" / "ns").mkdir(parents=True)
        (root / "sys" / "kernel" / "random").mkdir(parents=True)
        (root / "sys" / "kernel" / "random" / "boot_id").write_text(BOOT + "\n")
        (root / "stat").write_text(f"cpu 1 2 3\nbtime {int(self.btime)}\n")
        self.namespace(owner.INIT_PID_NS)
        self.mount(CLEAN_MOUNT)
        monkeypatch.setattr(owner, "PROC_ROOT", root)

    def namespace(self, value: str) -> None:
        link = self.root / "self" / "ns" / "pid"
        if link.is_symlink():
            link.unlink()
        os.symlink(value, link)

    def mount(self, tail: str) -> None:
        (self.root / "self" / "mountinfo").write_text(
            f"25 1 259:1 / / rw - ext4 /dev/root rw\n27 25 0:23 / {self.root} {tail}\n"
        )

    def process(self, pid: int, token: int) -> None:
        (self.root / str(pid)).mkdir()
        fields = ["0"] * 18
        (self.root / str(pid) / "stat").write_text(
            f"{pid} (sleep) S {' '.join(fields)} {token} 0 0\n"
        )


def _record(**changes) -> owner.OwnerRecord:
    values = {
        "schema": 2,
        "pid": OWNER_PID,
        "start_token": TOKEN,
        "boot_id": BOOT,
        "label": "cx",
        "created_at": time.time() - 500,
        "producer": "host-hygiene-cli",
    }
    values.update(changes)
    return owner.OwnerRecord(**values)


@pytest.fixture
def proc(tmp_path, monkeypatch) -> FakeProc:
    found = FakeProc(tmp_path / "proc", monkeypatch)
    found.process(1, 1)
    found.process(4242, TOKEN + 7)
    return found


def test_given_a_legacy_record_whose_token_no_process_holds_then_it_is_dead(proc):
    assert owner.liveness(_record()) is owner.Liveness.DEAD


def test_given_a_pid_that_exits_mid_scan_then_the_scan_still_proves_the_owner_dead(proc):
    (proc.root / "999").mkdir()

    assert owner.liveness(_record()) is owner.Liveness.DEAD


@pytest.mark.parametrize(
    "tail",
    [
        "rw,nosuid,nodev,noexec,relatime shared:5 - proc proc rw,hidepid=2",
        "rw,nosuid,nodev,noexec,relatime shared:5 - proc proc rw,hidepid=invisible",
        "rw,hidepid=1 shared:5 - proc proc rw",
        "rw,nosuid,nodev,noexec,relatime shared:5 - proc proc rw,subset=pid",
        "rw,relatime shared:5 - tmpfs tmpfs rw",
    ],
)
def test_given_a_proc_mount_that_can_hide_processes_then_the_owner_stays_unknown(proc, tail):
    proc.mount(tail)

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_an_unlisted_proc_mount_then_the_owner_stays_unknown(proc):
    (proc.root / "self" / "mountinfo").write_text("25 1 259:1 / / rw - ext4 /dev/root rw\n")

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_hidepid_zero_then_nothing_is_hidden_and_the_owner_is_dead(proc):
    proc.mount("rw,relatime shared:5 - proc proc rw,hidepid=0")

    assert owner.liveness(_record()) is owner.Liveness.DEAD


def test_given_a_pass_outside_the_init_pid_namespace_then_the_owner_stays_unknown(proc):
    proc.namespace("pid:[4026532999]")

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_a_token_that_is_not_a_raw_starttime_then_the_owner_stays_unknown(proc):
    wall_micros = int(time.time() * 1_000_000)

    assert owner.liveness(_record(start_token=wall_micros)) is owner.Liveness.UNKNOWN


def test_given_a_process_stat_that_cannot_be_read_then_the_whole_scan_is_unknown(proc):
    (proc.root / "5150" / "stat").mkdir(parents=True)

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_a_malformed_process_stat_then_the_whole_scan_is_unknown(proc):
    (proc.root / "5150").mkdir()
    (proc.root / "5150" / "stat").write_text("garbage")

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_another_process_holding_the_token_then_the_owner_stays_unknown(proc):
    proc.process(31337, TOKEN)

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_the_record_pid_still_present_then_the_owner_stays_unknown(proc):
    proc.process(OWNER_PID, TOKEN + 99)

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_an_unreadable_current_boot_id_then_the_owner_stays_unknown(proc):
    (proc.root / "sys" / "kernel" / "random" / "boot_id").unlink()

    assert owner.liveness(_record()) is owner.Liveness.UNKNOWN


def test_given_a_record_without_a_boot_id_written_before_this_boot_then_it_is_dead(proc):
    record = _record(boot_id=None, created_at=proc.btime - 60)

    assert owner.liveness(record) is owner.Liveness.DEAD


def test_given_a_record_without_a_boot_id_written_in_this_boot_then_it_stays_unknown(proc):
    assert owner.liveness(_record(boot_id=None)) is owner.Liveness.UNKNOWN


def test_given_a_record_with_a_pid_namespace_then_the_legacy_scan_is_not_used(proc):
    record = _record(pid_ns="pid:[4026532999]")
    (proc.root / "4242" / "ns").mkdir()
    os.symlink(record.pid_ns, proc.root / "4242" / "ns" / "pid")

    assert owner.liveness(record) is owner.Liveness.UNKNOWN
