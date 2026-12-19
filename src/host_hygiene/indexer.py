"""Keep churn directories out of the OS file indexer (Spotlight, tracker), from a tracked list.

The list lives in ``data/indexer.toml`` (or a file named with ``--config``) and is read at call
time. ``plan`` shows the change, ``apply`` makes it, ``status`` reports each path. Backends:

* macOS: the Search Privacy list, key ``Exclusions`` in the volume's ``VolumeConfiguration.plist``
  (root only; ``apply`` prints the one ``sudo`` command when it is not root and prompts for
  nothing).
* Linux: tracker's ``ignored-directories`` GSettings key.
* Windows: reported as unsupported until a backend exists.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG = Path(__file__).parent / "data" / "indexer.toml"
MACOS_PLIST = Path("/System/Volumes/Data/.Spotlight-V100/VolumeConfiguration.plist")
MACOS_RESTART = ("launchctl", "kickstart", "-k", "system/com.apple.metadata.mds")
TRACKER_SCHEMA = "org.freedesktop.Tracker3.Miner.Files"
TRACKER_SETTING = "ignored-directories"
PLATFORMS = ("macos", "linux", "windows")

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess]


class IndexerError(Exception):
    """A configuration or backend problem the caller should report, not trace."""


def current_platform() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess:
    return subprocess.run(list(argv), capture_output=True, text=True, check=False)  # noqa: S603


@dataclass(frozen=True)
class Plan:
    platform: str
    wanted: list[str]
    present: list[str]
    to_add: list[str]
    skipped_missing: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.to_add

    def as_json(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "wanted": self.wanted,
            "present": self.present,
            "to_add": self.to_add,
            "skipped_missing": self.skipped_missing,
            "clean": self.clean,
        }


def expand(path: str, home: Path | None = None) -> str:
    """Expand ``~`` and environment variables; return a normalized absolute path."""
    base = str(home) if home else None
    text = os.path.expandvars(path)
    if base and (text == "~" or text.startswith("~/")):
        text = base + text[1:]
    else:
        text = os.path.expanduser(text)
    return os.path.normpath(text)


def load_paths(
    config: Path | None, platform: str, profile: str | None = None, home: Path | None = None
) -> list[str]:
    """Return the expanded, de-duplicated exclusion list for a platform and optional profile."""
    source = config or DEFAULT_CONFIG
    try:
        data = tomllib.loads(source.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise IndexerError(f"cannot read indexer config {source}: {exc}") from exc
    if platform not in PLATFORMS:
        raise IndexerError(f"unknown platform {platform!r}")
    paths = list(data.get(platform, {}).get("exclude", []))
    if profile:
        overlay = data.get("profile", {}).get(profile)
        if overlay is None:
            raise IndexerError(f"unknown indexer profile {profile!r} in {source}")
        extra = overlay.get(platform, {})
        paths += list(extra.get("exclude", []))
        drop = {expand(p, home) for p in extra.get("include", [])}
        paths = [p for p in paths if expand(p, home) not in drop]
    seen: dict[str, None] = {}
    for item in paths:
        seen.setdefault(expand(item, home), None)
    return list(seen)


def _macos_read(plist: Path) -> list[str]:
    try:
        with plist.open("rb") as handle:
            return [str(p) for p in plistlib.load(handle).get("Exclusions", [])]
    except FileNotFoundError:
        return []
    except PermissionError as exc:
        raise IndexerError(
            f"cannot read {plist}: it is root-only; run `sudo host-hygiene indexer status`"
        ) from exc


def _tracker_read(run: Runner) -> list[str]:
    done = run(("gsettings", "get", TRACKER_SCHEMA, TRACKER_SETTING))
    if done.returncode != 0:
        raise IndexerError(f"gsettings get failed: {done.stderr.strip() or 'no tracker schema'}")
    text = done.stdout.strip()
    if text.startswith("@as"):
        text = text[3:].strip()
    try:
        value = _parse_gvariant_list(text)
    except ValueError as exc:
        raise IndexerError(f"cannot parse gsettings output {text!r}") from exc
    return value


def _parse_gvariant_list(text: str) -> list[str]:
    import ast

    parsed = ast.literal_eval(text)
    if not isinstance(parsed, list):
        raise ValueError(text)
    return [str(item) for item in parsed]


def read_present(platform: str, plist: Path = MACOS_PLIST, run: Runner = _run) -> list[str]:
    if platform == "macos":
        return _macos_read(plist)
    if platform == "linux":
        return _tracker_read(run)
    raise IndexerError(f"no indexer backend for {platform} yet")


def make_plan(
    platform: str,
    wanted: Sequence[str],
    *,
    plist: Path = MACOS_PLIST,
    run: Runner = _run,
    include_missing: bool = False,
) -> Plan:
    present = read_present(platform, plist, run)
    keep = [p for p in wanted if include_missing or os.path.exists(p)]
    skipped = [p for p in wanted if p not in keep]
    return Plan(platform, list(keep), present, [p for p in keep if p not in present], skipped)


def _backup(plist: Path) -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%S")
    target = plist.with_name(f"{plist.name}.hygiene-{stamp}.bak")
    shutil.copy2(plist, target)
    return target


def apply_plan(
    plan: Plan,
    *,
    plist: Path = MACOS_PLIST,
    run: Runner = _run,
    restart: bool = True,
    is_root: bool | None = None,
) -> dict[str, Any]:
    """Make the change. Idempotent: a clean plan writes nothing."""
    if plan.clean:
        return {"changed": False, "added": []}
    if plan.platform == "linux":
        merged = [*plan.present, *plan.to_add]
        quoted = "[" + ", ".join(repr(p) for p in merged) + "]"
        done = run(("gsettings", "set", TRACKER_SCHEMA, TRACKER_SETTING, quoted))
        if done.returncode != 0:
            raise IndexerError(f"gsettings set failed: {done.stderr.strip()}")
        return {"changed": True, "added": plan.to_add}
    if plan.platform != "macos":
        raise IndexerError(f"no indexer backend for {plan.platform} yet")
    root = (os.geteuid() == 0) if is_root is None else is_root
    if not root:
        raise PermissionError("macOS exclusions live in a root-only file")
    with plist.open("rb") as handle:
        data = plistlib.load(handle)
    data["Exclusions"] = [*data.get("Exclusions", []), *plan.to_add]
    backup = _backup(plist)
    # Written in place after the backup above: this package renames files only in state.py.
    plist.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))
    restarted = False
    if restart:
        restarted = run(MACOS_RESTART).returncode == 0
    return {"changed": True, "added": plan.to_add, "backup": str(backup), "restarted": restarted}


def sudo_command(argv: Sequence[str]) -> str:
    """The exact command a user runs to finish an apply that needs root."""
    return "sudo " + " ".join(["host-hygiene", "indexer", *argv])
