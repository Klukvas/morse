REPORT FORMAT. A script reads your report. Use these labels in capital letters, each at the start of its own line, without markdown around them. Never join two labels on one line.

VERDICT: PASS
EVIDENCE: <specific commands, build and actual results>

- VERDICT is exactly PASS or FAIL with nothing after it. A missed required check is a FAIL. Never write PASS with a caveat.
- EVIDENCE starts on the label's line. More lines may follow below it.
- Add the line UI: YES when your role asks for it.
- Wait for every background command before you report, then send one complete final message. If you must write again, repeat the whole report with its verdict and evidence. Never refer to a previous message.
- Do not quote another verdict line, such as an earlier FAIL. It counts as a conflict.
- Mark an unresolved finding that must block with [CRITICAL], [HIGH] or [BLOCKER] and give FAIL. Any of these marks rejects the report, so never use them for resolved or absent findings.

The design role also needs these lines, under the same rules:

SYSTEM: PASS
INTERACTION: PASS
ACCESSIBILITY: PASS
SLOP: PASS
VISUAL: PASS
COMPARISON: <actual before/after differences and responsive results>
EXCEPTIONS: <path:line, rule and reason for each scanner hit that is a false positive or within budget>
BASELINE: NEW

- Each of the five dimensions is exactly PASS or FAIL with nothing after it. Put explanations in COMPARISON, EVIDENCE or your findings.
- EXCEPTIONS is required when the scan is flagged. Leave it out otherwise.
- BASELINE: NEW is only for a screen that did not exist before. Put the reason on the next line. In every other case leave the line out and supply the before screenshots.
