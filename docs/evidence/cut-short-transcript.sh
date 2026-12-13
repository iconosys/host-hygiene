#!/usr/bin/env bash
set -u -o pipefail
HH="$1"
WORK="$2"
PY="$3"
BUDGET="${4:-1}"
DIRS="${5:-200}"
mkdir -p "$WORK/scratch" "$WORK/state"
cd "$WORK"
cat > host-hygiene.toml <<EOF
[package]
apply = true
state_dir = "$WORK/state"
manifest_limit = 50000
residency_unreadable_allow = [
  { name = "sshd", root_parent = "sshd" },
  { name = "(sd-pam)", parent_exe = "/usr/lib/systemd/systemd", started_within_seconds = 5 },
]

[[root]]
name = "scratch"
path = "$WORK/scratch"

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
time_budget_seconds = $BUDGET
EOF

owner() {
  sleep 600 > /dev/null 2>&1 &
  OWNER_PID=$!
  OWNER_ROOT=$("$HH" scratch-root --label "$1" --owner-pid "$OWNER_PID" --root scratch --config host-hygiene.toml)
  echo "\$ host-hygiene scratch-root --label $1 --owner-pid $OWNER_PID --root scratch"
  echo "${OWNER_ROOT/#$WORK/<demo>}"
}
summary() {
  "$PY" -c '
import json, sys
value = json.load(sys.stdin)
work = sys.argv[1]
print("outcome:", value["outcome"])
for report in value["classes"]:
    print("class:", report["class"], "status:", report.get("status"),
          "reclaimed:", report.get("reclaimed"), "deferred:", report.get("deferred"))
    for row in report.get("details", []):
        print("  ", row["action"], row["stage"] + "/" + row["reason"],
              row["target"].replace(work, "<demo>"), row.get("detail", ""))
    for row in report.get("chunked") or []:
        print("   chunked", row["path"].replace(work, "<demo>"),
              "chunks_reclaimed=%s entries_left=%s" % (row["chunks_reclaimed"], row["entries_left"]))
' "$WORK"
}

echo "## Config: one owner-root class, time_budget_seconds = $BUDGET"
sed "s#$WORK#<demo>#g" host-hygiene.toml
echo
owner a
PA=$OWNER_PID RA=$OWNER_ROOT
for dir in $(seq -w 1 "$DIRS"); do
  mkdir "$RA/d$dir"
  (cd "$RA/d$dir" && touch $(seq -f "f%03g" 1 100))
done
owner b
PB=$OWNER_PID
owner c
PC=$OWNER_PID
kill "$PA" "$PB" "$PC"
wait "$PA" "$PB" "$PC" 2>/dev/null
echo
echo "## The three owners have exited. Root a holds $(find "$RA" | wc -l) entries; b and c hold only their owner record."
for pass in $(seq 1 15); do
  echo
  echo "## Pass $pass"
  echo "\$ host-hygiene run --pass fast --config host-hygiene.toml"
  "$HH" run --pass fast --config host-hygiene.toml | summary
  echo "\$ ls scratch"
  ls scratch | sed 's/^/  /'
  echo "\$ cat state/over-limit/session-scratch.json"
  if [[ -e state/over-limit/session-scratch.json ]]; then
    sed "s#$WORK#<demo>#g" state/over-limit/session-scratch.json
    echo
  else
    echo "(no file)"
  fi
  [[ -z "$(ls scratch)" ]] && break
done
