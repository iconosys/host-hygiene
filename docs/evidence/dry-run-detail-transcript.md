# Dry-run detail rows: sizes, named keeps and excluded entries (CLI transcript)

This is the real `host-hygiene` CLI from this branch (0.2.11) on a Linux host, run by
[dry-run-detail-transcript.sh](dry-run-detail-transcript.sh) against a synthetic root in a fresh
temporary directory, shown here as `/tmp/hh-dry-run`. The config is plan-only and the command is a
dry run, so nothing was removed. The root holds five entries, each made to reach one row state:

| Entry | Made as | Row |
|---|---|---|
| `run-old` | 1 MiB file, 3 hours old | `planned`, 1060864 bytes |
| `run-young` | 64 KiB file, just written | kept `age/too-young`, 77824 bytes |
| `run-many` | 300 empty files, 3 hours old, over `manifest_limit = 200` | kept `manifest/over-limit`, detail `more than manifest_limit = 200 entries` |
| `run-locked` | 128 KiB file and a nested mode 000 `quarantine/0` directory, 3 hours old | kept `manifest/unknown`, detail `scandir EACCES: <that directory>`, `size_partial` true |
| `xdg-state-1000` | 32 KiB file, 3 hours old, matched by `exclude = ["xdg-state*"]` | kept `config/excluded`, detail naming the pattern, the class and `host-hygiene.toml:16` |

`size_bytes` counts allocated blocks, so each tree reads its file plus its directories' blocks.
The `run-locked` walk could not list the mode 000 directory, so its size is what it counted and
`size_partial` is true. The excluded row is not counted under `refused`. The complete output, with
the temporary directory renamed and re-indented by `python3 -m json.tool`, is
[dry-run.json](dry-run-detail-transcript/dry-run.json).

```text
$ host-hygiene --version
host-hygiene 0.2.11
$ cat host-hygiene.toml
[package]
apply = false
state_dir = "/tmp/hh-dry-run/state"
manifest_limit = 200
dry_run_size_seconds = 30

[[root]]
name = "residue"
path = "/tmp/hh-dry-run/root"

[[class]]
name = "test-residue"
kind = "age-residue"
roots = ["residue"]
match = ["*"]
exclude = ["xdg-state*"]
min_age_seconds = 3600
require = ["no-flock", "visible"]

[[pass]]
name = "fast"
classes = ["test-residue"]
every_seconds = 300
$ host-hygiene run --pass fast --dry-run --config host-hygiene.toml
(exit 0)
```
