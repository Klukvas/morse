# Automatic check sequence

Use the task ID returned by begin and the current package (main for the parent). Supply a common neutral brief with the plan, scope, base, current stage, project-specific checks and acceptance matrix. Include local preview instructions, themes, test fixtures and relevant routes for UI. No author conclusions, credentials, verdict template or developer role in this brief. The launcher appends each role's contract and writes private reports to a new scratch directory.

```bash
MORSE_TASK="$ID" MORSE_PACKAGE="$PACKAGE" "$M/check.sh" "$R" "$BRIEF" "$NEW_REPORT_DIRECTORY" medium
MORSE_TASK="$ID" MORSE_PACKAGE="$PACKAGE" python3 -I "$M/morse.py" checks "$R"
```

Use high effort for risk areas. The sequence runs fresh workers from the profile's chain for verification, review, conditional design and live QA. Only a single unambiguous PASS with specific evidence under the matching check role advances the release. Code 66 means failed or incomplete evidence. A worker without quota is replaced by the next in the chain. Exhausting the chain stops checks with code 75. Read the failed report, dispatch a fix only when appropriate and rerun. Keep previous reports. A checkpoint, an audit or a test-writing run never counts as a release check. Use individual roles through `run-worker.sh auto` for targeted retries on the same candidate. A new verification invalidates subsequent passes.

The controller detects UI changes in tracked, added, deleted or integrated files relative to the merge base. For indirect changes pass `--ui` to begin or have the verifier or reviewer return `UI: YES`. These signals add coverage. They cannot suppress a detected UI change. Add the Design stage to the checklist as soon as it becomes required. Run the independent design role even if the scanner reports no hits. Shared components, assets and native code still need a rendered check. Respect the project's design decisions, classify by surface, and escalate blockers.

Small UI edits get a focused interaction and responsive comparison. A new screen requires the entire flow. A redesign includes all affected pages, themes, responsive states and before/after evidence. Check each local preview against the intended build. Screenshots are private and stored per attempt outside the repository. Never use real customer data. A standalone ui-audit job uses the currently displayed state only and cannot authorize shipping.

Run extra independent review or QA opinions via the audit role when required by size. Collect their verdicts before shipping. Any unresolved high-risk finding blocks. The combined result after integration must pass its own sequence. If the branch base changed, reconcile remote effects, refresh the branch, then use `refresh "$R" "origin/$BASE"` under the same ID from main. This clears prior approvals without resetting the task budget. Never reset a pending operation automatically.
