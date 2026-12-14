# The gate's defer ceiling: end-to-end CLI transcript

Recorded on macOS against this branch with `defer-ceiling-transcript.sh` and a throwaway config
and state directory, shown as `<demo>`. Each `run` line is followed by a one-line summary of its
JSON result and then its stderr. The gate first sleeps 30 s against `timeout_seconds = 3`, so
every read times out; `max_defer_seconds = 20`. A scheduled run here takes about 6 s, so the
fourth run is the first one whose `skipped-gate` streak has lasted 20 s, and it runs. The gate
then exits 3 (HOLD): the run that cleaned ended the streak, so the next two runs defer again.

```text
# gate sleeps 30 s against timeout_seconds = 3, max_defer_seconds = 20
$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml
outcome=skipped-gate reason=timeout gate.reason=timeout overridden=False override=-
host-hygiene: gate deferred: exit=None reason=timeout verdict=None hold=None
$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml
outcome=skipped-gate reason=timeout gate.reason=timeout overridden=False override=-
host-hygiene: gate deferred: exit=None reason=timeout verdict=None hold=None
$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml
outcome=skipped-gate reason=timeout gate.reason=timeout overridden=False override=-
host-hygiene: gate deferred: exit=None reason=timeout verdict=None hold=None
$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml
outcome=completed reason=- gate.reason=timeout overridden=True override=defer-ceiling
host-hygiene: gate overridden at the defer ceiling: exit=None reason=timeout verdict=None hold=None

# gate exits 3 (HOLD): the run that cleaned started a new window, so it defers again
$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml
outcome=skipped-gate reason=gate-exit-3 gate.reason=gate-exit-3 overridden=False override=-
host-hygiene: gate deferred: exit=3 reason=gate-exit-3 verdict=HOLD hold=io-pressure
$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml
outcome=skipped-gate reason=gate-exit-3 gate.reason=gate-exit-3 overridden=False override=-
host-hygiene: gate deferred: exit=3 reason=gate-exit-3 verdict=HOLD hold=io-pressure

$ host-hygiene status --config <demo>/host-hygiene.toml
host-hygiene: gate deferred: exit=3 reason=gate-exit-3 verdict=HOLD hold=io-pressure
fast	fresh	last_success=1797227978.152662
gate	deferred	verdict=HOLD	hold=io-pressure	not walked
```

Re-run: `bash docs/evidence/defer-ceiling-transcript.sh <host-hygiene> <empty work dir> <python>`.
