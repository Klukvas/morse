#!/usr/bin/env bash
# Dispatch fresh workers and stop at the first missing or failing result.
# A stage that already passed on this exact tree, branch and base is kept. --fresh starts over.
set -euo pipefail
umask 077
usage() { echo "usage: check.sh REPO BRIEF NEW_REPORT_DIRECTORY [low|medium|high] [--fresh]" >&2; exit 64; }
[[ $# -ge 3 && $# -le 5 ]] || usage
repo=$(cd "$1" && pwd -P)
dir=$(cd "$(dirname "$0")" && pwd -P)
source "$dir/runtime.sh"
trap_signals stop_relay
brief=$2
[[ -s $brief ]] || exit 64
parent=$(cd "$(dirname "$3")" && pwd -P)
reports="$parent/$(basename "$3")"
[[ $reports != "$repo/"* ]] || exit 64
effort=medium
is_fresh=0
for option in "${@:4}"; do
  case $option in
    low|medium|high) effort=$option ;;
    "") ;;
    --fresh) is_fresh=1 ;;
    *) usage ;;
  esac
done
mkdir "$reports"

# Prints run, kept or skip for a stage. Reads the state of the current tree, branch and base.
stage_action() {
  python3 -I -c '
import json, sys
state, role = json.load(sys.stdin), sys.argv[1]
print("skip" if role not in state["required"] else "kept" if role in state["passed"] else "run")' "$1"
}
for role in verify review design live; do
  state=$(python3 -I -B "$dir/morse.py" checks "$repo")
  action=$(stage_action "$role" <<<"$state")
  # A new verify drops every later pass, so starting over only has to force this one.
  if [[ $role == verify && $is_fresh == 1 ]]; then action=run; fi
  case $action in
    skip) continue ;;
    kept) echo "KEPT $role (already passed on this exact tree)"; continue ;;
  esac
  echo "CHECK $role"
  if relay "$dir/run-worker.sh" auto "$role" "$repo" "$brief" "$reports/$role.md" "$effort"; then
    echo "PASS $role"
  else
    rc=$?
    echo "STOP $role ($rc) $reports/$role.md" >&2
    if [[ $rc == 67 ]]; then
      echo "Only the report format was rejected. Run check.sh again on the unchanged tree to repeat $role." >&2
    fi
    exit "$rc"
  fi
done
state=$(python3 -I -B "$dir/morse.py" checks "$repo")
python3 -I -c 'import json,sys; r=json.load(sys.stdin); print("VERIFIED",r["stamp"]["tree"]) if not r["missing"] else sys.exit(66)' <<<"$state"
