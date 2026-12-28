# Which login the claude CLI uses for a workspace. Sourced by run-worker.sh.
# Pet needs its own login, so personal projects never use a company plan.
readonly PERSONAL_CLAUDE_DIR="$HOME/.claude-personal"

# is_personal_login: succeeds when the login in CLAUDE_CONFIG_DIR is signed in and is not a company plan.
is_personal_login() {
  claude auth status 2>/dev/null | python3 -I -c '
import json, sys
try:
    status = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
company = status.get("subscriptionType") in ("team", "enterprise")
sys.exit(0 if status.get("loggedIn") is True and not company else 1)'
}

# use_claude_login MODE: exports the login and sets claude_limit_name, because each account has its own limit.
use_claude_login() {
  case $1 in
    work)
      unset CLAUDE_CONFIG_DIR
      claude_limit_name=claude
      ;;
    pet)
      export CLAUDE_CONFIG_DIR="$PERSONAL_CLAUDE_DIR"
      claude_limit_name=claude-personal
      is_personal_login || {
        echo "run-worker: no personal claude login in $PERSONAL_CLAUDE_DIR. The owner signs in with: CLAUDE_CONFIG_DIR=\"$PERSONAL_CLAUDE_DIR\" claude auth login" >&2
        return 1
      }
      ;;
    custom) claude_limit_name=claude ;;
    *)
      echo "run-worker: no claude login rule for workspace mode: ${1:-empty}" >&2
      return 1
      ;;
  esac
}
