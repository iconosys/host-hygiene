#!/usr/bin/env bash
set -u -o pipefail
HH="$1"
WORK="$2"
PY="$3"
mkdir -p "$WORK/tmp" "$WORK/attest-scratch" "$WORK/state"
NOOP="$WORK/noop.py"
printf '%s\n' 'import json' 'print(json.dumps({"reclaimed": 0, "bytes_freed": 0, "refused": 0, "errors": []}))' > "$NOOP"
cd "$WORK"
cat > host-hygiene.toml <<EOF
[package]
apply = true
state_dir = "$WORK/state"
event_budget_seconds = 60
residency_unreadable_allow = [
  { name = "sshd", root_parent = "sshd" },
  { name = "(sd-pam)", parent_exe = "/usr/lib/systemd/systemd", started_within_seconds = 5 },
]

[[root]]
name = "tmp"
path = "$WORK/tmp"

[[root]]
name = "attest-scratch"
path = "$WORK/attest-scratch"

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
run = ["$PY", "$NOOP"]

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
EOF

show() {
  echo "\$ ls state/events/pending state/events/done tmp attest-scratch"
  ls state/events/pending state/events/done tmp attest-scratch 2>&1
  for item in state/events/pending/*.json; do
    [[ -e "$item" ]] && { echo "\$ cat $item"; cat "$item"; }
  done
  echo
}
owner() {
  sleep 3000 > /dev/null 2>&1 &
  PID=$!
  echo "\$ host-hygiene scratch-root --label $1 --owner-pid $PID --root $2"
  "$HH" scratch-root --label "$1" --owner-pid "$PID" --root "$2" --config host-hygiene.toml
}
event() {
  echo "\$ host-hygiene event agent-end --pid $1"
  local started ended
  started=$(date +%s.%N)
  "$HH" event agent-end --pid "$1" --config host-hygiene.toml
  local code=$?
  ended=$(date +%s.%N)
  echo "(exit $code, elapsed $(python3 -c "print(f'{$ended - $started:.1f}')") s, event_budget_seconds = 60)"
}

echo "\$ host-hygiene --version"
"$HH" --version
echo
echo "## Config: the fleet's owner classes and event budget"
cat host-hygiene.toml
echo

echo "## 1. An attest owner exits: its claim is ready in 3600 s, past the drain's 60 s horizon"
owner attest attest-scratch; ATTEST=$PID
kill "$ATTEST"; wait "$ATTEST" 2>/dev/null
event "$ATTEST"
show

echo "## 2. A session owner exits while that claim is pending: the event waits out the 60 s grace and reaps"
owner session tmp; SESSION=$PID
kill "$SESSION"; wait "$SESSION" 2>/dev/null
event "$SESSION"
show

echo "## 3. The timer path: a scheduled pass drains what is ready and leaves the attest claim pending"
echo "\$ host-hygiene run --pass daily --scheduled"
"$HH" run --pass daily --scheduled --config host-hygiene.toml
echo "(exit $?)"
show
