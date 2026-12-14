#!/usr/bin/env bash
# Drive `host-hygiene run --pass fast --scheduled` against a gate that never answers in time,
# then against one that holds, and print what an operator sees at each step.
set -u -o pipefail
HH="$1"
WORK="$2"
PY="$3"
mkdir -p "$WORK/tmp" "$WORK/state"
cd "$WORK"
cat > gate.py <<'GATE'
import json, sys, time
mode = open(sys.argv[1]).read().strip()
if mode == "slow":
    time.sleep(30)
code = 3 if mode == "hold" else 0
print(json.dumps({"verdict": "HOLD" if code else "LOOK", "hold": "io-pressure" if code else None}))
raise SystemExit(code)
GATE
cat > summary.py <<'SUMMARY'
import json, sys
v = json.load(sys.stdin)
g = v.get("gate") or {}
print(
    f"outcome={v['outcome']} reason={v['reason'] or '-'} gate.reason={g.get('reason') or '-'}"
    f" overridden={g.get('overridden')} override={g.get('override') or '-'}"
)
SUMMARY
cat > host-hygiene.toml <<EOF
[package]
apply = true
state_dir = "$WORK/state"

[gate]
command = ["$PY", "$WORK/gate.py", "$WORK/gate-mode"]
timeout_seconds = 3
max_defer_seconds = 20

[[root]]
name = "tmp"
path = "$WORK/tmp"

[[class]]
name = "scratch"
kind = "owner-root"
roots = ["tmp"]
grace_seconds = 0

[[pass]]
name = "fast"
classes = ["scratch"]
every_seconds = 300
EOF

run_once() {
  echo "\$ host-hygiene run --pass fast --scheduled --config <demo>/host-hygiene.toml"
  "$HH" run --pass fast --scheduled --config host-hygiene.toml 2>err.txt | "$PY" summary.py
  sed "s#$WORK#<demo>#g" err.txt
}

echo "# gate sleeps 30 s against timeout_seconds = 3, max_defer_seconds = 20"
echo slow > gate-mode
for _ in 1 2 3 4 5 6 7 8 9 10; do
  run_once
  tail -n 1 state/history/pass-fast.jsonl | grep -q '"outcome": "completed"' && break
done

echo
echo "# gate exits 3 (HOLD): the run that cleaned started a new window, so it defers again"
echo hold > gate-mode
run_once
run_once

echo
echo "\$ host-hygiene status --config <demo>/host-hygiene.toml"
"$HH" status --config host-hygiene.toml 2>&1 | sed "s#$WORK#<demo>#g"
