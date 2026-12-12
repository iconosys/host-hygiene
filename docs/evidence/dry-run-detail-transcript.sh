#!/usr/bin/env bash
# Usage: dry-run-detail-transcript.sh HOST_HYGIENE WORK
# Builds a synthetic residue root under WORK (a fresh, empty directory) and runs a dry run.
set -u -o pipefail
HH="$1"
WORK="$2"
mkdir -p "$WORK/root" "$WORK/state"
cd "$WORK"
cat > host-hygiene.toml <<EOF
[package]
apply = false
state_dir = "$WORK/state"
manifest_limit = 200
dry_run_size_seconds = 30

[[root]]
name = "residue"
path = "$WORK/root"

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
EOF

old() {
  find "$1" -exec touch -h -d '3 hours ago' {} +
}
blob() {
  head -c "$2" /dev/zero > "$1"
}

mkdir -p root/run-old/pytest/case_0
blob root/run-old/pytest/case_0/data.bin 1048576
old root/run-old

mkdir -p root/run-young/pytest/case_0
blob root/run-young/pytest/case_0/data.bin 65536

mkdir -p root/run-many/pytest
for index in $(seq 1 300); do : > "root/run-many/pytest/f$index"; done
old root/run-many

mkdir -p root/run-locked/pytest/store/quarantine/0
blob root/run-locked/pytest/store/blob.bin 131072
old root/run-locked
chmod 000 root/run-locked/pytest/store/quarantine/0

mkdir -p root/xdg-state-1000/cache
blob root/xdg-state-1000/cache/state.db 32768
old root/xdg-state-1000

echo "\$ host-hygiene --version"
"$HH" --version
echo "\$ cat host-hygiene.toml"
cat host-hygiene.toml
echo "\$ host-hygiene run --pass fast --dry-run --config host-hygiene.toml"
"$HH" run --pass fast --dry-run --config host-hygiene.toml > dry-run.json
echo "(exit $?)"
chmod 700 root/run-locked/pytest/store/quarantine/0
