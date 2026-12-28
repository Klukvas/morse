# Work

Ask for the ticket and branch together before editing. If there is no ticket, use a short slug and the repository's commit convention. Use the workspace base and fetch it before branching. For new tickets enter plan mode first.

* Claude is the only worker for every role. A missing tool or exhausted quota stops the step. Report the reset time. Never send work to Codex or Cursor. The launcher refuses them by name and through the environment. A repository may impose tighter data controls.
* Even for S, find precedents in authorized code, compare 2–4 realistic options, list trade-offs and recommend one. Show the plan, touched files, exclusions and test matrix. Wait for the owner's decision before implementation. Stop again on plan drift. The owner decides medium and low findings.
* Require unit tests and lint at minimum, then a live check on a verified fresh build. Run the [automatic check sequence](checks.md), including design where applicable. Prepare the [evidence pack](artifacts.md) and review verdict before proposing the commit message.
* If a browser or simulator is unavailable to the worker, report the gap. Do not send code elsewhere.
* No automatic publication. Never use the Pet release or integration scripts. A worker cannot perform Git writes. Use the interactive parent's ordinary shell permission channel for owner-approved Git operations. With the guard missing or prompts unavailable, stop and report.
* Present the exact files and message. Wait for explicit approval to commit. Stage only reviewed literal paths, check the index, then issue one direct `git -C "<repo>" commit -m "<approved message>"` in a separate tool call. Require Allow. Show the resulting SHA. Wait for an independent explicit push request and run one direct `git -C "<repo>" push origin "<branch>"` with its own Allow. Revalidate branch, SHA and scope on any change.
* Never bundle commands, hide them in a wrapper, use a noninteractive permission mode, remember an Allow for later, or infer push from commit approval. PR creation, merge and deployment each require separate instructions and confirmation. A refusal stops that operation.
