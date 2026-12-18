#!/usr/bin/env bash
# Merge work-package branches into the feature branch — pet mode, no LLM involved.
#
# usage: integrate.sh <repo-dir> <dev|prod> <feature-branch> <package-branch>...
#        integrate.sh --continue <repo-dir> <dev|prod> <feature-branch> [remaining-branch...]
#
# exit: 0  merged — prints the merged SHA
#       3  conflict — the merge is LEFT IN PROGRESS; prints the conflicted files. A worker in
#          `dev` role resolves them (owned paths = those files, no commit), then run
#          `integrate.sh --continue …` with the branches that were not merged yet.
#       4  --continue found conflict markers still in the files
#       64 bad call (not a git repo, dirty tree, unknown branch, work-mode repo)
set -uo pipefail

readonly EXIT_CONFLICT=3
readonly EXIT_MARKERS=4
readonly EXIT_USAGE=64
source "$(dirname "$0")/runtime.sh" || exit 64

fail_usage() { echo "integrate: $*" >&2; exit "$EXIT_USAGE"; }

continuing=0
[[ ${1:-} == --continue ]] && { continuing=1; shift; }
[[ $# -ge 3 ]] && (( continuing || $# >= 4 )) \
  || fail_usage "usage: $0 [--continue] <repo-dir> <dev|prod> <feature-branch> <package-branch>..."
[[ -d $1 ]] || fail_usage "repo dir not found: $1"
repo=$(cd "$1" && pwd -P)
stage=$2 feature=$3
shift 3
[[ $stage == dev || $stage == prod ]] || fail_usage "stage must be dev or prod: $stage"
git_in() { git -C "$repo" "$@"; }
git_in rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail_usage "not a git repo: $repo"
_aw_helper="$(dirname "$0")/watch_event.py"
# Optional monitoring. Keep stdin, output, worker status and cleanup independent.
_aw_run="$$-${RANDOM}-${RANDOM}"
_aw_event() {
  [[ ${FACTORY_EVENTS_OFF:-0} != 1 && -n "${HOME:-}" && ! -e "${HOME:-}/.local/state/agents-watch/factory-off" ]] || return 0
  [[ -f "$_aw_helper" ]] || return 0
  /usr/bin/perl -e 'alarm 2; exec @ARGV or exit 1' python3 -I -B "$_aw_helper" \
    integrate "$_aw_run" "$$" "$repo" "$1" "${2:-0}" "" "" "" "" "" "" "$stage" "$feature" "" "" \
    </dev/null >/dev/null 2>&1 || :
  return 0
} 2>/dev/null
trap '_aw_event end "$?"' EXIT
_aw_event start

for branch in "$feature" "$@"; do
  git check-ref-format --branch "$branch" >/dev/null || fail_usage "invalid branch"
  git_in rev-parse --verify --quiet "refs/heads/$branch" >/dev/null || fail_usage "unknown branch: $branch"
done

reserve integrate - "$stage" "$@"
mark integrate
if (( continuing )); then
  git_in rev-parse --verify --quiet MERGE_HEAD >/dev/null || fail_usage "--continue: no merge in progress"
  [[ $(git_in rev-parse --abbrev-ref HEAD) == "$feature" ]] || fail_usage "--continue: not on $feature"
  git_in diff --name-only --diff-filter=U -z > /dev/null || fail_usage "cannot inspect conflicts"
  while IFS= read -r -d '' path; do
    if [[ -f "$repo/$path" ]] && grep -qE '^(<<<<<<<|=======$|>>>>>>>)' -- "$repo/$path"; then
      echo "conflict markers still present"; exit "$EXIT_MARKERS"
    fi
    git_in --literal-pathspecs add -- "$path" || fail_usage "cannot stage resolved file"
  done < <(git_in diff --name-only --diff-filter=U -z)
  git_in commit --quiet --no-edit || fail_usage "cannot conclude the merge"
  echo "resolved $(git_in log -1 --format=%s)"
else
  [[ -z $(git_in status --porcelain --untracked-files=no) ]] || fail_usage "tree has uncommitted changes"
  git_in checkout --quiet "$feature" || fail_usage "cannot check out $feature"
fi
for branch in "$@"; do
  message="Merge branch '$branch' into $feature"
  # Dev-stage projects keep GitHub Actions quiet: the pushed head carries [skip ci].
  [[ $stage == dev ]] && message+=$'\n\n[skip ci]'
  if ! git_in merge --no-ff --quiet -m "$message" "$branch" >/dev/null 2>&1; then
    conflicts=$(git_in diff --name-only --diff-filter=U)
    [[ -n $conflicts ]] || { git_in merge --abort; fail_usage "merge of $branch failed without conflicts"; }
    echo "CONFLICT merging $branch into $feature (merge left in progress):"
    echo "$conflicts"
    mark 'done'; exit "$EXIT_CONFLICT"
  fi
  echo "merged $branch"
  _aw_event package_merged
done
echo "MERGED $(git_in rev-parse HEAD)"
mark 'done'
