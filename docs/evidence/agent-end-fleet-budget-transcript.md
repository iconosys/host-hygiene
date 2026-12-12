# agent-end under the fleet's 60 s event budget: CLI transcript

The `host-hygiene` 0.2.10 CLI from this branch was installed into a temporary virtual environment
(`/home/user/hh-install`) on a Linux host (linux-host). It ran against a throwaway config and
state directory in `/home/user/hh-demo`. The config uses the fleet's owner classes and graces:
`session-scratch` (owner-root, 60 s), `session-leftovers` (owner-process, 60 s, `apply = false`)
and `attest-scratch` (owner-root, 3600 s), all in the `fast` pass on `agent-end`, with
`event_budget_seconds = 60`. The `daily` pass holds only a no-op command class. The two
`residency_unreadable_allow` entries are the same ones a fleet profile declares. Each owner is a
`sleep` process that is killed before its event is sent. Nothing is shortened. The script is
`agent-end-fleet-budget-transcript.sh` beside this file.

What each state shows:

1. An attest owner exits. Its claim is ready 3600 s after the owner's death, past the drain's
   60 s horizon. `event agent-end` returns `drained` in 0.2 s with no passes run, without
   waiting the claim out. The claim stays in `events/pending` with its `ready` stamp.
2. A session owner exits while that claim is pending. `event agent-end` returns `drained`,
   not `worker-busy`, after 60.5 s, inside twice the budget (120 s). It waited out the 60 s
   grace and the `fast` pass reclaimed the session root. The attest claim is still pending.
3. The timer path, `run --pass daily --scheduled`, reports the queue drain under `events`
   (the result of `drain_ready`): `status` is `drained` and no pass ran, because the attest claim
   is not ready yet. The claim is left in `pending`, and the attest root is kept.

```text
$ host-hygiene --version
host-hygiene 0.2.10

## Config: the fleet's owner classes and event budget
[package]
apply = true
state_dir = "/home/user/hh-demo/state"
event_budget_seconds = 60
residency_unreadable_allow = [
  { name = "sshd", root_parent = "sshd" },
  { name = "(sd-pam)", parent_exe = "/usr/lib/systemd/systemd", started_within_seconds = 5 },
]

[[root]]
name = "tmp"
path = "/home/user/hh-demo/tmp"

[[root]]
name = "attest-scratch"
path = "/home/user/hh-demo/attest-scratch"

[[class]]
name = "session-scratch"
kind = "owner-root"
roots = ["tmp"]
grace_seconds = 60
nested_depth = 64
nested_scan_max_entries = 200000

[[class]]
name = "session-leftovers"
kind = "owner-process"
apply = false
roots = ["tmp"]
grace_seconds = 60
term_seconds = 10

[[class]]
name = "attest-scratch"
kind = "owner-root"
roots = ["attest-scratch"]
grace_seconds = 3600
nested_depth = 64
nested_scan_max_entries = 200000

[[class]]
name = "noop"
kind = "command"
run = ["/home/user/hh-install/bin/python", "/home/user/hh-demo/noop.py"]

[[pass]]
name = "fast"
classes = ["session-leftovers", "session-scratch", "attest-scratch"]
every_seconds = 300
time_budget_seconds = 240
on = ["session-end", "agent-end", "pytest-end", "cx-end", "worktree-removed", "install", "pressure", "memory-pressure"]

[[pass]]
name = "daily"
classes = ["noop"]
every_seconds = 86400

## 1. An attest owner exits: its claim is ready in 3600 s, past the drain's 60 s horizon
$ host-hygiene scratch-root --label attest --owner-pid 1665223 --root attest-scratch
/home/user/hh-demo/attest-scratch/hh-attest-jmeie1kt
$ host-hygiene event agent-end --pid 1665223
{
  "count": 1,
  "key": "agent-end.pid-1665223.88429b92.json",
  "kind": "agent-end",
  "passes": [],
  "reason": "drained",
  "status": "queued"
}
(exit 0, elapsed 0.2 s, event_budget_seconds = 60)
$ ls state/events/pending state/events/done tmp attest-scratch
attest-scratch:
hh-attest-jmeie1kt

state/events/done:

state/events/pending:
agent-end.pid-1665223.88429b92.json

tmp:
$ cat state/events/pending/agent-end.pid-1665223.88429b92.json
{"count": 1, "first": 1797085667.8295176, "kind": "agent-end", "last": 1797085667.8295176, "ready": 1797089267.8295176, "schema": 1, "source": "pid:1665223"}

## 2. A session owner exits while that claim is pending: the event waits out the 60 s grace and reaps
$ host-hygiene scratch-root --label session --owner-pid 1665391 --root tmp
/home/user/hh-demo/tmp/hh-session-agc_2x1r
$ host-hygiene event agent-end --pid 1665391
{
  "count": 1,
  "key": "agent-end.pid-1665391.bcdc580b.json",
  "kind": "agent-end",
  "passes": [
    {
      "outcome": "completed",
      "pass": "fast",
      "trigger": "agent-end"
    }
  ],
  "reason": "drained",
  "status": "queued"
}
(exit 0, elapsed 60.5 s, event_budget_seconds = 60)
$ ls state/events/pending state/events/done tmp attest-scratch
attest-scratch:
hh-attest-jmeie1kt

state/events/done:
agent-end.json

state/events/pending:
agent-end.pid-1665223.88429b92.json

tmp:
$ cat state/events/pending/agent-end.pid-1665223.88429b92.json
{"count": 1, "first": 1797085667.8295176, "kind": "agent-end", "last": 1797085667.8295176, "ready": 1797089267.8295176, "schema": 1, "source": "pid:1665223"}

## 3. The timer path: a scheduled pass drains what is ready and leaves the attest claim pending
$ host-hygiene run --pass daily --scheduled
{
  "classes": [
    {
      "bytes_freed": 0,
      "class": "noop",
      "command": {
        "argv": [
          "/home/user/hh-install/bin/python",
          "/home/user/hh-demo/noop.py"
        ],
        "exit": 0,
        "reason": "",
        "result": {
          "bytes_freed": 0,
          "errors": [],
          "reclaimed": 0,
          "refused": 0
        }
      },
      "deferred": 0,
      "details": [],
      "kind": "command",
      "plan": [],
      "reason": "",
      "reclaimed": 0,
      "refused": {
        "command/refused": 0
      },
      "status": "completed",
      "would_remove": 0
    }
  ],
  "deferred_ran": [],
  "dry_run": false,
  "ended": 1797085728.8154268,
  "event_deadline": false,
  "events": {
    "passes": [],
    "reason": "",
    "status": "drained"
  },
  "memory": null,
  "outcome": "completed",
  "over_budget_notice": null,
  "pass": "daily",
  "pressure": false,
  "reason": "",
  "residency_unknown": null,
  "started": 1797085728.7385576,
  "trigger": "schedule",
  "visibility": {
    "blind": 0,
    "readable": 293,
    "reason": "",
    "state": "visible"
  },
  "volumes": []
}
(exit 0)
$ ls state/events/pending state/events/done tmp attest-scratch
attest-scratch:
hh-attest-jmeie1kt

state/events/done:
agent-end.json

state/events/pending:
agent-end.pid-1665223.88429b92.json

tmp:
$ cat state/events/pending/agent-end.pid-1665223.88429b92.json
{"count": 1, "first": 1797085667.8295176, "kind": "agent-end", "last": 1797085667.8295176, "ready": 1797089267.8295176, "schema": 1, "source": "pid:1665223"}

```
