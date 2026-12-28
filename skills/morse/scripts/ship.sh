#!/usr/bin/env bash
# Ship a reviewed change — pet mode, no LLM involved: commit → push → (CI) → merge → deploy.
#
# usage: ship.sh --repo DIR --branch B --stage dev|prod --message-file F --files-from F
#                [--base main] [--commit-only]
#                [--deploy-cmd CMD --smoke-cmd CMD --rollback-cmd CMD]
#   --files-from  the reviewed file list (one path per line) — only these are staged
#   --commit-only commit to B and stop (work-package sessions)
#   dev stage: `[skip ci]` closes the commit body, merge straight into the base branch
#   prod stage: push, open a PR, wait for GitHub CI (≤ FACTORY_CI_TIMEOUT s, default 1800),
#               merge only on green
#
# exit: 0  done — prints SHA, PR, deploy and smoke results; ROLLBACK line before any deploy
#       2  CI red — prints the failing checks (back to the developer)
#       3  nothing to ship, or staged files differ from the reviewed list
#       5  smoke check failed — inspect rollback status
#       6  deploy failed — inspect rollback status
#       7  rollback failed, manual intervention required
#       64 bad call    65 AI attribution found in the message or the added lines
set -uo pipefail

readonly EXIT_CI_RED=2
readonly EXIT_NOTHING=3
readonly EXIT_SMOKE=5
readonly EXIT_DEPLOY=6
readonly EXIT_USAGE=64
readonly EXIT_ATTRIBUTION=65
source "$(dirname "$0")/runtime.sh" || exit 64
readonly CI_TIMEOUT_SECONDS="${FACTORY_CI_TIMEOUT:-1800}"
readonly STEP_TIMEOUT_SECONDS="${FACTORY_DEPLOY_TIMEOUT:-1200}"
readonly ATTRIBUTION='co-authored-by|generated (with|by)|ai-generated|🤖'

fail_usage() { echo "ship: $*" >&2; exit "$EXIT_USAGE"; }
with_timeout() { local secs=$1; shift; perl -e 'alarm shift; exec @ARGV or die "exec: $!"' "$secs" "$@"; }

repo="" branch="" stage="" message_file="" files_from="" base="" commit_only=0
deploy_cmd="" smoke_cmd="" rollback_cmd=""
needs_value() { [[ $# -ge 2 && -n $2 ]] || fail_usage "$1 needs a value"; }
while [[ $# -gt 0 ]]; do
  [[ $1 == --commit-only ]] || needs_value "$@"
  case $1 in
    --repo) repo=$2; shift 2 ;;
    --branch) branch=$2; shift 2 ;;
    --stage) stage=$2; shift 2 ;;
    --message-file) message_file=$2; shift 2 ;;
    --files-from) files_from=$2; shift 2 ;;
    --base) base=$2; shift 2 ;;
    --commit-only) commit_only=1; shift ;;
    --deploy-cmd) deploy_cmd=$2; shift 2 ;;
    --smoke-cmd) smoke_cmd=$2; shift 2 ;;
    --rollback-cmd) rollback_cmd=$2; shift 2 ;;
    *) fail_usage "unknown argument: $1" ;;
  esac
done

[[ -d $repo ]] || fail_usage "--repo missing or not a dir"
repo=$(cd "$repo" && pwd -P)
[[ -n $branch ]] || fail_usage "--branch missing"
[[ $stage == dev || $stage == prod ]] || fail_usage "--stage must be dev or prod"
[[ -s $message_file ]] || fail_usage "--message-file missing or empty"
[[ -f $files_from ]] || fail_usage "--files-from missing"
if [[ -n $deploy_cmd ]]; then
  [[ -n $smoke_cmd && -n $rollback_cmd ]] || fail_usage "--deploy-cmd needs --smoke-cmd and --rollback-cmd"
fi
git_in() { git -C "$repo" "$@"; }
git_in rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail_usage "not a git repo: $repo"
[[ $(git_in rev-parse --abbrev-ref HEAD) == "$branch" ]] || fail_usage "wrong branch"
git check-ref-format --branch "$branch" >/dev/null || fail_usage "invalid branch"
[[ -z $deploy_cmd || $commit_only == 0 ]] || fail_usage "package cannot deploy"
_aw_helper="$(dirname "$0")/watch_event.py"
# Optional monitoring. Keep stdin, output, worker status and cleanup independent.
_aw_run="$$-${RANDOM}-${RANDOM}"
_aw_event() {
  [[ ${FACTORY_EVENTS_OFF:-0} != 1 && -n "${HOME:-}" && ! -e "${HOME:-}/.local/state/agents-watch/factory-off" ]] || return 0
  [[ -f "$_aw_helper" ]] || return 0
  /usr/bin/perl -e 'alarm 2; exec @ARGV or exit 1' python3 -I -B "$_aw_helper" \
    ship "$_aw_run" "$$" "$repo" "$1" "${2:-0}" "" "" "" "" "" "" "$stage" "$branch" "${pr:-}" "$commit_only" \
    </dev/null >/dev/null 2>&1 || :
  return 0
} 2>/dev/null
trap '_aw_event end "$?"' EXIT
_aw_event start

if [[ -z $base ]]; then
  base=$(git_in symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's#^origin/##')
  if [[ -z $base ]]; then
    if git_in show-ref --verify --quiet refs/heads/main; then base=main
    elif git_in show-ref --verify --quiet refs/heads/master; then base=master
    else fail_usage "specify --base"; fi
  fi
fi
git check-ref-format --branch "$base" >/dev/null || fail_usage "invalid base"
[[ $branch != main && $branch != master && $branch != "$base" ]] || fail_usage "ship from a feature branch, not $base"

# --- commit: only the reviewed files, never `git add -A` ---
message=$(cat "$message_file")
if grep -iqE "$ATTRIBUTION" <<<"$message"; then
  echo "ATTRIBUTION in the commit message — remove it"; exit "$EXIT_ATTRIBUTION"
fi
[[ $stage == dev ]] && message+=$'\n\n[skip ci]'

reviewed=$(scope reviewed "$files_from") || exit "$EXIT_NOTHING"
scope within "$files_from" --cached || exit "$EXIT_NOTHING"
if (( commit_only )); then reserve package - "$stage" "$base"; else reserve ship - "$stage" "$base"; fi
mark commit
while IFS= read -r path; do
  if [[ -e "$repo/$path" || -L "$repo/$path" ]] || git_in --literal-pathspecs ls-files --error-unmatch -- "$path" >/dev/null 2>&1; then
    # A tracked file under an ignored directory (e.g. scripts/) is refused by `add -A`; `add -u` stages it.
    if git_in --literal-pathspecs ls-files --error-unmatch -- "$path" >/dev/null 2>&1; then stage_mode=-u; else stage_mode=-A; fi
    git_in --literal-pathspecs add "$stage_mode" -- "$path" || { echo "cannot stage reviewed path: $path"; exit "$EXIT_NOTHING"; }
  fi
done <<<"$reviewed"
scope within "$files_from" --cached || exit "$EXIT_NOTHING"
morse assert-index "$$" >/dev/null || exit 64
if ! git_in diff --cached --quiet; then
  added=$(git_in diff --cached | grep -E '^\+')
  hits=$(grep -inE "$ATTRIBUTION" <<<"$added")
  if [[ -n $hits ]]; then
    echo "ATTRIBUTION in the added lines:"; head -5 <<<"$hits"
    exit "$EXIT_ATTRIBUTION"
  fi
  git_in commit --quiet -F - <<<"$message" || { echo "commit failed"; exit 1; }
  echo "COMMIT $(git_in rev-parse --short HEAD)"
elif [[ -z $(git_in log --oneline "$base..$branch" 2>/dev/null) ]]; then
  echo "NOTHING to ship on $branch"; exit "$EXIT_NOTHING"
else
  echo "COMMIT none new — shipping the commits already on $branch"
fi
_aw_event commit
if (( commit_only )); then mark 'done'; exit 0; fi

# Everything this branch would ship must be on the reviewed list — including earlier commits.
git_in fetch --quiet origin "refs/heads/$base:refs/remotes/origin/$base" || { echo "cannot fetch origin/$base"; exit 1; }
morse assert-base "$base" >/dev/null || exit 64
scope within "$files_from" "origin/$base...HEAD" || exit "$EXIT_NOTHING"
[[ -z $(git_in status --porcelain --untracked-files=normal) ]] || fail_usage "uncommitted changes remain"
git_in merge-base --is-ancestor "origin/$base" HEAD || fail_usage "base moved, reverify on current base"
branch_added=$(git_in diff "origin/$base...HEAD" | grep -E '^\+')
branch_hits=$(grep -inE "$ATTRIBUTION" <<<"$branch_added")
[[ -n $branch_hits ]] && { echo "ATTRIBUTION on the branch:"; head -5 <<<"$branch_hits"; exit "$EXIT_ATTRIBUTION"; }
ship_sha=$(git_in rev-parse HEAD)

# --- push and merge ---
mark push
git_in push --quiet -u origin "$ship_sha:refs/heads/$branch" || { echo "push of $branch failed"; exit 1; }
echo "PUSHED $branch"
_aw_event push

if [[ $stage == prod ]]; then
  pr=$(cd "$repo" && gh pr view "$branch" --json url --jq .url 2>/dev/null)
  if [[ -z $pr ]]; then
    pr=$(cd "$repo" && gh pr create --base "$base" --head "$branch" --title "$(head -1 <<<"$message")" \
           --body "$(tail -n +3 <<<"$message")") || { echo "PR create failed"; exit 1; }
  fi
  echo "PR $pr"
  _aw_event pr
  _aw_event ci_start
  ci_fail() {
    echo "CI BLOCKED: $1"
    _aw_event ci_failed
    mark ci_red
    exit "$EXIT_CI_RED"
  }
  check_target() {
    local target
    target=$(cd "$repo" && gh pr view "$pr" --json headRefOid,baseRefName,state --jq '[.headRefOid,.baseRefName,.state] | join(" ")') || return 1
    [[ $target == "$ship_sha $base OPEN" ]]
  }
  check_target || ci_fail "unexpected PR head, base or state"
  for ((n=0; n<18; n++)); do
    listing=$(cd "$repo" && gh pr checks "$pr" 2>&1)
    grep -qi 'no checks reported' <<<"$listing" || break
    [[ -d "$repo/.github/workflows" || $n -lt 2 ]] || break
    sleep 10
  done
  if grep -qi 'no checks reported' <<<"$listing"; then ci_fail "no checks registered"; fi
  checks=$(cd "$repo" && with_timeout "$CI_TIMEOUT_SECONDS" gh pr checks "$pr" --watch --fail-fast 2>&1) ||
    { tail -12 <<<"$checks"; ci_fail "checks failed or timed out"; }
  ok=$(cd "$repo" && gh pr checks "$pr" --json bucket --jq 'any(.[]; .bucket=="pass") and all(.[]; .bucket=="pass" or .bucket=="skipping")') || ci_fail "no reliable result"
  [[ $ok == true ]] || ci_fail "no passing check or incomplete CI"
  check_target || ci_fail "PR changed"
  echo "CI GREEN"
  _aw_event ci_pass
  mark merge
  (cd "$repo" && gh pr merge "$pr" --merge --match-head-commit "$ship_sha") \
    || { echo "PR merge failed (or the PR head moved past the checked commit)"; exit 1; }
  actual=$(cd "$repo" && gh pr view "$pr" --json state,mergeCommit,headRefOid,baseRefName --jq '[.state,.mergeCommit.oid,.headRefOid,.baseRefName] | join(" ")') || exit 1
  read -r pr_state merged pr_head pr_base <<<"$actual"
  if [[ $pr_state != MERGED || ! $merged =~ ^[0-9a-f]{40,64}$ || $pr_head != "$ship_sha" || $pr_base != "$base" ]]; then
    echo "Merge pending or unconfirmed. Reconcile before retry."; exit 1
  fi
  echo "MERGED $pr $merged"
else
  mark merge
  git_in checkout --quiet "$base" && git_in pull --quiet --ff-only origin "$base" \
    || { echo "cannot update $base"; exit 1; }
  [[ $(git_in rev-parse HEAD) == "$(git_in rev-parse "origin/$base")" ]] && git_in merge-base --is-ancestor HEAD "$ship_sha" || fail_usage "base diverged"
  git_in merge --no-ff --quiet -m "Merge branch '$branch'"$'\n\n[skip ci]' "$ship_sha" \
    || { git_in merge --abort 2>/dev/null; echo "merge into $base failed — conflict"; exit 1; }
  [[ $(git_in rev-parse "HEAD^{tree}") == "$(git_in rev-parse "$ship_sha^{tree}")" ]] || fail_usage "unexpected merge content"
  git_in push --quiet origin "$base" || { echo "push of $base failed"; exit 1; }
  expected_merge=$(git_in rev-parse HEAD)
  git_in branch --quiet -d "$branch"
  git_in push --quiet origin --delete "$branch" 2>/dev/null
  echo "MERGED $branch into $base $(git_in rev-parse --short HEAD)"
fi

# --- deploy ---
_aw_event merge
[[ -z $deploy_cmd ]] && { echo "DEPLOY skipped (no --deploy-cmd)"; _aw_event deploy_skipped; mark 'done'; exit 0; }
git_in checkout --quiet "$base" && git_in pull --quiet --ff-only origin "$base" \
  || { echo "cannot update $base — not deploying"; exit "$EXIT_DEPLOY"; }
git_in merge-base --is-ancestor "$ship_sha" HEAD \
  || { echo "$base does not contain the shipped commit $ship_sha — not deploying"; exit "$EXIT_DEPLOY"; }
[[ $(git_in rev-parse HEAD) == "$(git_in rev-parse "origin/$base")" ]] || fail_usage "unpublished local commits"
if [[ $stage == dev && $(git_in rev-parse HEAD) != "$expected_merge" ]]; then fail_usage "base changed after merge"; fi
if [[ $stage == prod ]]; then
  [[ $merged == "$(git_in rev-parse HEAD)" ]] || fail_usage "base changed after merge"
fi
[[ $(git_in rev-parse "HEAD^{tree}") == "$(git_in rev-parse "$ship_sha^{tree}")" ]] || fail_usage "merged content differs from verified tree"
mark deploy
echo "DEPLOY SHA $(git_in rev-parse --short HEAD)"
_aw_event deploy_start
echo "ROLLBACK target must be recorded before release"
rollback() { mark rollback; (cd "$repo" && with_timeout "$STEP_TIMEOUT_SECONDS" bash -c "$rollback_cmd") >/dev/null 2>&1 \
               && { echo "ROLLED BACK"; _aw_event rolled_back; } || { echo "ROLLBACK FAILED — owner must act"; _aw_event rollback_failed; exit 7; }; }
if ! (cd "$repo" && with_timeout "$STEP_TIMEOUT_SECONDS" bash -c "$deploy_cmd" >/dev/null 2>&1); then
  _aw_event deploy_failed; echo "DEPLOY FAILED:";  rollback; exit "$EXIT_DEPLOY"
fi
echo "DEPLOYED"
_aw_event deployed
if ! (cd "$repo" && with_timeout "$STEP_TIMEOUT_SECONDS" bash -c "$smoke_cmd" >/dev/null 2>&1); then
  _aw_event smoke_failed; echo "SMOKE FAILED:";  rollback; exit "$EXIT_SMOKE"
fi
echo "SMOKE OK"
_aw_event smoke_pass
mark 'done'
