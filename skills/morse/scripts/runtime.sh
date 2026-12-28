# Shared task policy. All entry points retain their original positional arguments.
umask 077
M_DIR=$(cd "$(dirname "$0")" && pwd -P) || exit 64
morse() { python3 -I -B "$M_DIR/morse.py" "$1" "${repo:?}" "${@:2}"; }
reserve() {
  MORSE_ATTEMPT=$(morse reserve "$1" "$2" "$3" "$$" "${@:4}") || exit 64
  export MORSE_ATTEMPT
}
# Run a command so that a signal reaches it, wait for its cleanup, then stop.
relay() { "$@" & wait "$!"; }
stop_relay() {
  local pid rc=0
  trap '' TERM INT HUP
  for pid in $(jobs -p); do
    kill -TERM "$pid" 2>/dev/null || :
    wait "$pid" || rc=$?
  done
  (( rc != 70 )) || exit 70
  exit "$1"
}
trap_signals() { trap "$1 129" HUP; trap "$1 130" INT; trap "$1 143" TERM; }
mark() { morse mark "$1" "$$" >/dev/null || exit 70; }
scope() { python3 -I -B "$M_DIR/scope.py" "$1" "${repo:?}" "${@:2}"; }
