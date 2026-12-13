# A proof cut short by the pass budget: end-to-end CLI transcript

Recorded against this branch (0.2.21) with `docs/evidence/cut-short-transcript.sh`, a
throwaway config and state directory shown as `<demo>`, and a 0.3 s pass budget so that a
10001-entry dead owner root cannot be proved and reclaimed whole inside one pass on the recording host. Roots
b and c hold only their owner record. The summary lines come from each pass's JSON: one line
per detail row (action, stage/reason, target) and one per `chunked` row.

What it shows:

- Pass 1: a proved whole, but the re-proof inside its delete is cut short, so a is moved back.
  It gets a `deferred flock/pass-deadline` row and the over-limit memory records it with
  `"cut": true`. Before 0.2.21 this outcome read `kept flock/unknown`, and a slow first root
  was proved first again on every pass.
- Pass 2: the cursor is past a, so b is reclaimed. The re-proof inside c's delete is cut short
  in the same way, and c is listed and recorded like a.
- Pass 3 on: a and c go to chunked reclaim. a loses a chunk on the passes where a chunk proof
  fits in the budget. At this budget a chunk re-proof is itself sometimes cut short
  (`kept flock/unknown` on a chunk), and in passes 6 and 11 a short-lived process on the host
  whose open files could not be read kept chunks. Neither stops the next pass.
- Pass 6 and 7: c, which holds nothing to chunk, finishes chunking and is reclaimed whole.
- The run stops after 15 passes with a still being chunked and its record still in place.

The 0.3 s budget is far below any real configuration; it stands in for a root whose proof
takes longer than a 60 s event budget. `tests/test_cut_short_proof.py` checks the same
behaviour with a fake clock.

Command: `bash docs/evidence/cut-short-transcript.sh <host-hygiene> <demo> <python> 0.3 99`

```text
## Config: one owner-root class, time_budget_seconds = 0.3
[package]
apply = true
state_dir = "<demo>/state"
manifest_limit = 50000
residency_unreadable_allow = [
  { name = "sshd", root_parent = "sshd" },
  { name = "(sd-pam)", parent_exe = "/usr/lib/systemd/systemd", started_within_seconds = 5 },
]

[[root]]
name = "scratch"
path = "<demo>/scratch"

[[class]]
name = "session-scratch"
kind = "owner-root"
roots = ["scratch"]
grace_seconds = 0
chunk_entries = 1000

[[pass]]
name = "fast"
classes = ["session-scratch"]
every_seconds = 300
time_budget_seconds = 0.3

$ host-hygiene scratch-root --label a --owner-pid 1669860 --root scratch
<demo>/scratch/hh-a-z3m2a7ir
$ host-hygiene scratch-root --label b --owner-pid 1670596 --root scratch
<demo>/scratch/hh-b-ud769dci
$ host-hygiene scratch-root --label c --owner-pid 1670748 --root scratch
<demo>/scratch/hh-c-8h3ispyp

## The three owners have exited. Root a holds 10001 entries; b and c hold only their owner record.

## Pass 1
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 3
   deferred flock/pass-deadline <demo>/scratch/hh-a-z3m2a7ir 
$ ls scratch
  hh-a-z3m2a7ir
  hh-b-ud769dci
  hh-c-8h3ispyp
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 2
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: completed
class: session-scratch status: completed reclaimed: 1 deferred: 1
   removed proof/all-checks-held <demo>/scratch/hh-b-ud769dci 
   deferred flock/pass-deadline <demo>/scratch/hh-c-8h3ispyp 
$ ls scratch
  hh-a-z3m2a7ir
  hh-c-8h3ispyp
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}, "<demo>/scratch/hh-c-8h3ispyp": {"cut": true, "key": [66305, 2516801, 1797200401674174389]}}

## Pass 3
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 2
   kept flock/unknown <demo>/scratch/hh-a-z3m2a7ir/d01 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
  hh-c-8h3ispyp
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}, "<demo>/scratch/hh-c-8h3ispyp": {"cut": true, "key": [66305, 2516801, 1797200401674174389]}}

## Pass 4
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 2
   kept flock/unknown <demo>/scratch/hh-a-z3m2a7ir/d01 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
  hh-c-8h3ispyp
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}, "<demo>/scratch/hh-c-8h3ispyp": {"cut": true, "key": [66305, 2516801, 1797200401674174389]}}

## Pass 5
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 2
   kept flock/unknown <demo>/scratch/hh-a-z3m2a7ir/d01 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
  hh-c-8h3ispyp
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}, "<demo>/scratch/hh-c-8h3ispyp": {"cut": true, "key": [66305, 2516801, 1797200401674174389]}}

## Pass 6
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: completed
class: session-scratch status: completed reclaimed: 0 deferred: 0
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d01 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d10 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d19 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d28 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d37 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d46 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d55 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d64 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d73 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d82 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d91 pid 1662370 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=10001
   chunked <demo>/scratch/hh-c-8h3ispyp chunks_reclaimed=0 entries_left=2
class: quarantine-purge status: completed reclaimed: 0 deferred: 0
$ ls scratch
  hh-a-z3m2a7ir
  hh-c-8h3ispyp
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 7
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 1 deferred: 1
   removed proof/all-checks-held <demo>/scratch/hh-c-8h3ispyp 
   kept flock/unknown <demo>/scratch/hh-a-z3m2a7ir/d01 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 8
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 1 deferred: 1
   removed proof/all-checks-held <demo>/scratch/hh-a-z3m2a7ir/d01 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=1 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 9
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 1 deferred: 1
   removed proof/all-checks-held <demo>/scratch/hh-a-z3m2a7ir/d10 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=1 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 10
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 1 deferred: 1
   removed proof/all-checks-held <demo>/scratch/hh-a-z3m2a7ir/d19 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=1 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 11
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 1
   kept residency/unreadable-same-user-process <demo>/scratch/hh-a-z3m2a7ir/d28 pid 1671805 (git, unreadable, denied open_files); see [package] residency_unreadable_allow
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 12
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 1
   kept flock/unknown <demo>/scratch/hh-a-z3m2a7ir/d28 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 13
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 1
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 14
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 1
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}

## Pass 15
$ host-hygiene run --pass fast --config host-hygiene.toml
outcome: partial-deferred
class: session-scratch status: deferred reclaimed: 0 deferred: 1
   kept flock/unknown <demo>/scratch/hh-a-z3m2a7ir/d28 
   chunked <demo>/scratch/hh-a-z3m2a7ir chunks_reclaimed=0 entries_left=None
$ ls scratch
  hh-a-z3m2a7ir
$ cat state/over-limit/session-scratch.json
{"<demo>/scratch/hh-a-z3m2a7ir": {"cut": true, "key": [66305, 2366541, 1797200401297173829]}}
```
