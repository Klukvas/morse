#!/bin/bash
# One fake for codex, claude and cursor-agent. TEST selects the behavior, TEST_<worker> overrides it.
me=${0##*/}; me=${me%-agent}; out=
role=$(sed -n 's/.*ROLE: \([a-z-]*\).*/\1/p' <<<"$*" | head -1)
if [[ $me == claude && $1 == auth ]]; then
  echo "${CLAUDE_CONFIG_DIR:-default}" >> "$HOME/logins"
  cat "$HOME/claude_status"
  exit 0
fi
echo "$me" >> "$HOME/launched"
echo "$me $*" >> "$HOME/arguments"
if [[ $me == claude ]]; then echo "${CLAUDE_CONFIG_DIR:-default}" >> "$HOME/claude_dirs"; fi
while [[ $# -gt 0 ]]; do
  case $1 in
    -C|--workspace) cd "$2" || exit 1; shift 2 ;;
    -o) out=$2; shift 2 ;;
    *) shift ;;
  esac
done
[[ $GIT_ALLOW_PROTOCOL == none ]] || exit 8
own=TEST_$me; mode=${!own:-$TEST}
echo "$me ${MORSE_EVIDENCE:-} ${MORSE_PW_WS:-}" >> "$HOME/context"
say() { if [[ -n $out ]]; then echo "$1" >> "$out"; else echo "$1"; fi; }

case "$mode" in
  ok) echo ok > "file a" ;;
  scope) echo bad > other; echo bad > "file a" ;;
  secret) echo bad > deep/nest/.env ;;
  link) rm -f "file a"; ln -s "$HOME/victim" "file a"; exit 1 ;;
  commit) git commit --allow-empty -qm forbidden && exit 7 ;;
  quota)
    echo "partial $me" > "file a"; echo junk > "junk $me"
    case $me in
      codex) echo "ERROR: You’ve hit your usage limit. Visit https://chatgpt.com/settings/usage to purchase more credits or try again at 11:59 PM." >&2 ;;
      cursor) echo "Error: You've hit your usage limit You've saved \$464 on API model usage this month with Pro. Switch to a different model or set a Spend Limit to continue with this model. Your usage limits will reset when your monthly cycle ends on $(date -v+5d +%m/%d/%Y)" >&2 ;;
      claude) echo "You've hit your weekly limit · resets 11:58pm" ;;
    esac
    exit 1 ;;
  banner*)
    # A real report that only mentions a limit. The last digit is the exit code.
    echo ok > "file a"
    say "VERDICT: PASS"
    say "EVIDENCE: usage limit reached banner renders"
    say "Usage limit reached banner now renders."
    exit "${mode#banner}" ;;
  bare*) echo ok > "file a"; say "Usage limit reached banner now renders."; exit "${mode#bare}" ;;
  polite) say "You've hit your weekly limit · resets 11:58pm"; echo ok > "file a"; exit 0 ;;
  tree)
    # Children that keep editing: one ignores SIGTERM, one detaches from the parent and its group.
    perl -e '$SIG{TERM} = $SIG{INT} = $SIG{HUP} = "IGNORE"; while (1) { select(undef, undef, undef, 0.3); open(F, ">", "file a"); print F "late"; close F }' &
    python3 - <<'DETACH'
import subprocess, sys
loop = "import time\nwhile True:\n    time.sleep(0.3)\n    open('late file', 'w').write('late')\n"
subprocess.Popen([sys.executable, "-c", loop], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
DETACH
    echo ready > "$HOME/ready"
    exec perl -e 'select(undef, undef, undef, 60)' ;;
  linger)
    # A normal exit after a scope violation, with a child that keeps writing.
    echo bad > other
    perl -e 'while (1) { select(undef, undef, undef, 0.2); open(F, ">", "other"); print F "late"; close F }' >/dev/null 2>&1 & ;;
  script)
    # The test writes the report for a role to report_<role>. Other roles pass.
    if [[ $role == design ]]; then cp "$HOME/"*.png "$MORSE_EVIDENCE/images/" 2>/dev/null; fi
    if [[ -f $HOME/report_$role ]]; then say "$(cat "$HOME/report_$role")"; exit 0; fi ;;
  sleep) exec perl -e 'select(undef, undef, undef, 60)' ;;
  quota_index) echo x > staged; git add staged; echo "ERROR: You’ve hit your usage limit." >&2; exit 1 ;;
  crash) echo "rate limit exceeded in src/limiter.ts, usage limit reached for user 7" >&2; exit 1 ;;
  hang) echo "ERROR: You’ve hit your usage limit." >&2; exec perl -e 'select(undef, undef, undef, 9)' ;;
esac

if [[ $mode == fail ]]; then say "VERDICT: FAIL"; exit 0; fi
say "VERDICT: PASS"
say "EVIDENCE: isolated fixture"
if [[ $mode == visual ]]; then
  cp "$HOME/"*.png "$MORSE_EVIDENCE/images/"
  for line in 'VISUAL: PASS' 'SYSTEM: PASS' 'INTERACTION: PASS' 'ACCESSIBILITY: PASS' 'SLOP: PASS' \
    'COMPARISON: label updated, controls aligned'; do say "$line"; done
fi
