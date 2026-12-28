#!/usr/bin/env bash
# Dispatch fresh workers and stop at the first missing or failing result.
set -euo pipefail
umask 077
[[ $# == 3 || $# == 4 ]] || { echo "usage: check.sh REPO BRIEF NEW_REPORT_DIRECTORY [effort]" >&2; exit 64; }
repo=$(cd "$1" && pwd -P)
dir=$(cd "$(dirname "$0")" && pwd -P)
source "$dir/runtime.sh"
trap_signals stop_relay
brief=$2
[[ -s $brief ]] || exit 64
parent=$(cd "$(dirname "$3")" && pwd -P)
reports="$parent/$(basename "$3")"
[[ $reports != "$repo/"* ]] || exit 64
mkdir "$reports"
effort=${4:-medium}
for role in verify review design live; do
  if [[ $role == design ]]; then
    state=$(python3 -I -B "$dir/morse.py" checks "$repo")
    design=$(python3 -I -c 'import json,sys; print(int("design" in json.load(sys.stdin)["required"]))' <<<"$state")
    [[ $design == 1 ]] || continue
  fi
  echo "CHECK $role"
  if relay "$dir/run-worker.sh" auto "$role" "$repo" "$brief" "$reports/$role.md" "$effort"; then
    echo "PASS $role"
  else
    rc=$?
    echo "STOP $role ($rc) $reports/$role.md" >&2
    exit "$rc"
  fi
done
state=$(python3 -I -B "$dir/morse.py" checks "$repo")
python3 -I -c 'import json,sys; r=json.load(sys.stdin); print("VERIFIED",r["stamp"]["tree"]) if not r["missing"] else sys.exit(66)' <<<"$state"
