# Shared task policy. All entry points retain their original positional arguments.
umask 077
M_DIR=$(cd "$(dirname "$0")" && pwd -P) || exit 64
morse() { python3 -I -B "$M_DIR/morse.py" "$1" "${repo:?}" "${@:2}"; }
reserve() {
  MORSE_ATTEMPT=$(morse reserve "$1" "$2" "$3" "$$" "${@:4}") || exit 64
  export MORSE_ATTEMPT
}
mark() { morse mark "$1" "$$" >/dev/null || exit 70; }
scope() { python3 -I -B "$M_DIR/scope.py" "$1" "${repo:?}" "${@:2}"; }
