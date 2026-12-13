# The [gate] command: end-to-end CLI transcript

Recorded against this branch (0.2.20) with a throwaway config and state directory, shown as
`<demo>`, so no host state was read or written. The gate is a small script that prints the
`maintenance-gate-deferral/v1` JSON object and exits with the code held in a file: 3 for the
first three commands, then 0. The root holds nothing to reclaim, so the cleared pass reclaims
nothing; the tests in `tests/test_gate.py` prove what is and is not reclaimed.

```text
# gate exits 3
$ host-hygiene run --pass fast --config <demo>/host-hygiene.toml
host-hygiene: gate deferred: exit=3 reason=gate-exit-3 verdict=full-hold hold=io-pressure
{
  "classes": [],
  "deferred_ran": [],
  "dry_run": false,
  "ended": 1797167623.8579905,
  "event_deadline": false,
  "events": {
    "passes": [],
    "reason": "",
    "status": "drained"
  },
  "gate": {
    "defer": true,
    "exit_code": 3,
    "hold": "io-pressure",
    "overridden": false,
    "reason": "gate-exit-3",
    "verdict": "full-hold"
  },
  "memory": null,
  "outcome": "skipped-gate",
  "over_budget_notice": null,
  "pass": "fast",
  "pressure": false,
  "reason": "gate-exit-3",
  "residency_unknown": null,
  "started": 1797167623.8316174,
  "trigger": "manual",
  "visibility": null,
  "volumes": []
}
(exit 0)

$ host-hygiene event session-end --config <demo>/host-hygiene.toml
host-hygiene: gate deferred: exit=3 reason=gate-exit-3 verdict=full-hold hold=io-pressure
{
  "count": 1,
  "key": "session-end.none.140bedbf.json",
  "kind": "session-end",
  "passes": [],
  "reason": "skipped-gate",
  "status": "queued"
}
(exit 0)

$ host-hygiene status --config <demo>/host-hygiene.toml
host-hygiene: gate deferred: exit=3 reason=gate-exit-3 verdict=full-hold hold=io-pressure
fast	fresh	last_success=None
gate	deferred	verdict=full-hold	hold=io-pressure	not walked
(exit 0)

# gate exits 0
$ host-hygiene run --pass fast --config <demo>/host-hygiene.toml
{
  "classes": [
    {
      "bytes_freed": 0,
      "class": "scratch",
      "command": null,
      "deferred": 0,
      "details": [],
      "kind": "owner-root",
      "over_budget": [],
      "plan": [],
      "reason": "",
      "reclaimed": 0,
      "refused": {},
      "status": "completed",
      "would_remove": 0
    },
    {
      "bytes_freed": 0,
      "class": "quarantine-purge",
      "command": null,
      "deferred": 0,
      "details": [],
      "kind": "quarantine",
      "plan": [],
      "reason": "",
      "reclaimed": 0,
      "refused": {},
      "status": "completed",
      "would_remove": 0
    }
  ],
  "deferred_ran": [],
  "dry_run": false,
  "ended": 1797167624.498778,
  "event_deadline": false,
  "events": {
    "passes": [],
    "reason": "",
    "status": "drained"
  },
  "gate": {
    "defer": false,
    "exit_code": 0,
    "hold": null,
    "overridden": false,
    "reason": "",
    "verdict": "clear"
  },
  "memory": null,
  "outcome": "completed",
  "over_budget_notice": null,
  "pass": "fast",
  "pressure": false,
  "reason": "",
  "residency_unknown": null,
  "started": 1797167624.4476562,
  "trigger": "manual",
  "visibility": {
    "blind": 0,
    "readable": 259,
    "reason": "",
    "state": "visible"
  },
  "volumes": []
}
(exit 0)

$ host-hygiene status --config <demo>/host-hygiene.toml
fast	fresh	last_success=1797167624.498778
(exit 0)
```
