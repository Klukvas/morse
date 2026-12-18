# Independent opinions

Give each audit worker just the goal, plan or diff boundaries, its lens and the required output. Launch read-only opinions together where available. Never show another reviewer's answer. Use a fresh run for every review, verifier and QA pass.

* Plan opinions cover precedent and architecture, scope and simplicity, risk, and testability in that order.
* Review checks correctness, security where relevant, and conventions. For M combine correctness and conventions. For L add an independent security or regression review.
* QA checks coverage of the planned matrix and regressions independently.

Require a VERDICT line with approve, approve-with-changes or reject, a severity and file/line for each finding, a concrete remedy, and preferred option for planning. Retry a missing verdict once. No verdict means blocked.

Deduplicate by root cause and keep the highest severity. Confirm disputed evidence through a fresh audit. A majority cannot dismiss a concrete failure. Prefer the simplest viable option without unresolved high risks. Record decisions and rationale. Work presents the choice to the owner. Pet decides and proceeds.
