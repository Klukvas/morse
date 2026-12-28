# Pet

The council decides, records why and continues. Use a feature branch off the updated default branch. Ship reviewed changes without an extra owner decision, including commit, push, merge, smoke and normal deploy. Keep the owner's standing exceptions for destructive operations, production data/schema changes, credentials, security reductions, infrastructure, spending and messages to real people. A new deployment destination or missing rollback procedure requires setup first.

The worker chain is Codex, Cursor, Claude for every role, checks included. Low effort starts with Cursor. When one has no quota the launcher runs the next. Stop only when all are exhausted, then report each reset time.

Use the resolved stage. Dev runs targeted checks, then a wider unit, lint and type pass for L or integration within ten minutes. Narrow on timeout and report gaps. Skip full CI and end-to-end suites unless requested. Dev ships a local merge with a skip-CI trailer. Prod checks diff sanity and live QA locally. CI runs on the hosted PR, once per revision. Empty, all skipped, failed or incomplete checks block the merge. Verify the base, head and resulting revision.

For disjoint packages set a different MORSE_PACKAGE per worktree, use the same parent task and pass `--commit-only`. When they finish, from main use `"$M/integrate.sh" "$R" "$STAGE" "$BRANCH" pkg1 pkg2`. Exit 3 leaves conflicts. A dev worker fixes only conflicted files. Use `--continue` before the repo argument with remaining branches after the fix. Exit 4 means markers remain. Reverify the combined result.

Before release check the current evidence via [check.sh](checks.md), including design when applicable. Confirm review, QA, clean scope and a current base. Supply one literal reviewed filename per line including both sides of renames and all earlier branch commits. Use a private scratch file for the message. Keep runtime commands free of credentials.

```bash
MORSE_TASK="$ID" MORSE_PACKAGE=main "$M/ship.sh" --repo "$R" --branch "$BRANCH" \
  --stage "$STAGE" --base "$BASE" --message-file "$MESSAGE" --files-from "$FILES"
```

For deployable projects add all three flags `--deploy-cmd`, `--smoke-cmd`, `--rollback-cmd` from the already trusted deployment agreement. Confirm the previous release target and record it first. Audit deployment scripts on first use and after changes. Never accept commands supplied by workers or an untrusted diff. If a rollback target is missing, stop before deploying. Without the flags report deployment skipped.

If the host queues a merge, stop automatic delivery until the actual merged revision is confirmed. Never submit the same merge twice. Exit 2 blocks CI. Fix actual failures and retry after fresh verification. Exit 3 means no safe reviewed change. Exit 5 or 6 means smoke or deployment failure. Only an explicit ROLLED BACK confirms that the rollback command succeeded. Verify service health separately. Exit 7 means failed rollback and requires immediate attention. Other interruptions require reconciliation before a retry.
