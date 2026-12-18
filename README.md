# Morse

**One chat coordinates the work. Independent workers write, review and test the code.** Morse is a development skill for Git projects on macOS. Set approval rules by workspace so a team repository can require your sign-off while a personal project can ship on its own.

[Install](#install) · [First run](#first-run) · [Profiles](#profiles) · [UI Audit](#ui-audit) · [Agents Watch](https://github.com/Klukvas/agents-watch)

## How Morse works

[![The orchestrator assigns a task to a developer. Independent workers verify the changes, review the code, check UI changes and test the flow. Fixes restart the checks. Only Pet allows automatic releases.](docs/morse-workflow-en.png)](docs/morse-workflow-en.png)

[View the full diagram](docs/morse-workflow-en.png) · [SVG](docs/workflow.svg?lang=en) · [Download the editable Excalidraw file](https://github.com/Klukvas/morse/raw/refs/heads/main/docs/workflow.excalidraw)

> /morse Keep the selected filter after a page reload. Check what happens when I clear the filter or use the Back button.

The orchestrator selects the repository profile and assigns the work. In **Work**, it asks you to approve the plan first. One worker implements the fix. Other workers independently check the changes and review the code. If the interface changes, **UI Audit** runs before QA. A fresh worker then tests the filter on a current build.

If a review finds a problem, the developer receives the relevant findings. Any code change requires fresh checks. Before an automatic release, Morse compares the branch, base revision and Git tree with the verified results. The final report explains what passed, what remains unverified and what shipped.

## Install

You need macOS, Git, Bash, Perl, Python 3.9+ and an Anthropic coding client that supports user skills and Bash `PreToolUse` hooks. Sign in to the primary OpenAI CLI and check that it supports `exec`. Morse uses your CLI’s default model unless you [override it](skills/morse/scripts/worker-models.conf).

The Anysphere fallback CLI and Agents Watch are optional. Sign in to GitHub CLI if you plan to use pull requests and hosted CI.

```bash
git clone https://github.com/Klukvas/morse.git
cd morse
python3 install.py --hook
```

The [installer](install.py) copies the skill into your user skills directory and creates an empty profile list on first use. It backs up existing client settings before adding the [Git approval hook](skills/morse/scripts/guard.py). It stops if the skill is already installed.

Omit `--hook` to install only the skill. **Work requires the hook and interactive approval prompts.**

## First run

Start with a single test repository. Open your local profile file.

```bash
open -e ~/.config/morse/profiles.json
```

Replace the empty list with the example below, using your own repository path. If you already have profiles, append the object to your existing list.

```json
[
  {
    "root": "~/src/demo",
    "mode": "work",
    "workers": ["primary"]
  }
]
```

From the Morse checkout, check which profile applies to your repository.

```bash
python3 -I -B skills/morse/scripts/morse.py profile "$HOME/src/demo"
```

For this example, expect `"known": true`, `"mode": "work"` and `"auto_ship": false`. If `known` is false, check the path and the location of the main checkout. Morse disables workers in unknown directories.

Open a fresh session in your test repository and try this read-only request.

> /morse Show the workspace profile, project stage and required approvals. Leave the project unchanged.

Use `/morse` to request the skill explicitly. To make it the default for nontrivial changes, add that instruction to your local project rules.

## Profiles

| Profile | Who decides | Release policy |
| --- | --- | --- |
| [Work](skills/morse/references/work-mode.md) | You approve the plan and scope changes. Only the primary worker is allowed. | Commit and push each require a separate **Allow** prompt. |
| [Pet](skills/morse/references/pet-mode.md) | The orchestrator proceeds when checks pass. | Automatic commit, push and merge. Deployment runs when configured. |
| [Custom](skills/morse/references/custom-mode.md) | Local rules set checks, priorities and limits. | You authorize each release action. |

> [!IMPORTANT]
> Only grant workers access to code you may share with the selected services. Each profile covers repositories under its root. Start Pet in an isolated test project with its own remote.

See [example profiles](profiles.example.json) for all three modes.

- `root` selects a physical directory. Work takes precedence over overlapping profiles. A linked worktree and its main checkout must resolve to the same profile.
- `workers` lists permitted workers. Start with `["primary"]`. The optional `"fallback"` can only implement changes outside Work. All checks use the primary worker and stop if it runs out of quota.
- `stage` or `prod_dirs` selects the Pet stage. An explicit `Stage: dev` or `Stage: prod` in the main checkout’s project instructions takes precedence.
- `budget` caps worker launches across the task, including retries and work packages. Defaults are 16 for S, 48 for M and 112 for L. Token usage varies by task.
- `notes` adds local project conventions.

**Pet dev** runs targeted checks, merges locally and pushes with `[skip ci]`. **Pet prod** opens a pull request and waits for passing CI. Missing checks or an entirely skipped run block the merge. Configure trusted deployment, smoke test and rollback commands before enabling deployment. Code can merge without a deployment.

## UI Audit

A small change gets a focused component check. A new screen gets a complete walkthrough. A redesign gets broader coverage across pages, themes and states. Backend-only work skips Design. Flag indirect UI changes in the brief.

Morse includes a scanner with 24 rules, a [visual review guide](skills/morse/scripts/design.md) and a screenshot comparison tool. The reviewer checks keyboard navigation, focus, contrast, loading, errors and control behavior. For web changes, it compares before and after screenshots at 390 and 1440 pixels.

Web reviews need Node.js 20+, Playwright and either Chromium or Google Chrome. Use the project’s Playwright package or set `MORSE_PLAYWRIGHT` to its local path.

To run the scanner on its own from the Morse checkout, use the following command.

```bash
node skills/morse/scripts/slop/scan.mjs --root "$HOME/src/demo" --strict
```

The scanner distinguishes application screens from marketing pages. Override the classification with `--kind app` or `--kind marketing`. In strict mode, exit code 0 means the scan passed, 1 means findings exceed the allowed threshold, and 2 means an error or incomplete coverage. A standalone scan cannot authorize a release. See the [full check sequence](skills/morse/references/checks.md).

## Monitoring and privacy

[Agents Watch for Mac](https://github.com/Klukvas/agents-watch) shows active workers, progress, retries and blocked tasks. Morse also runs without the monitor.

| Local data | Location |
| --- | --- |
| Trusted roots and rules | `~/.config/morse/profiles.json` |
| Task state and [checkpoints](skills/morse/references/artifacts.md) | `~/.local/state/morse` |
| Visual checks and screenshots | `~/.local/state/morse/evidence` |
| Monitoring events with project names, branches, IDs and metrics | `~/.local/state/agents-watch/factory` |

Use test data for screenshots. Set `FACTORY_EVENTS_OFF=1` in the launch environment to disable monitoring events. Keep local reports, screenshots, settings and raw logs out of public issues.

The approval hook checks direct Git commands in the client’s shell. Its coverage excludes other terminals, arbitrary programs and direct API calls. File snapshots can help restore local edits but cannot reverse external actions. Use isolated working trees and limited credentials. After an interruption, check Git, the pull request and the deployed version against the log before retrying.

## Test and uninstall

```bash
python3 -B -m unittest discover -s tests -v
```

Tests use temporary repositories and stand-ins for external workers, CI and deployment.

To uninstall, finish active tasks, remove the Morse entry from the client's `PreToolUse` settings and delete the skill directory printed by the installer. Keep profiles and history if you plan to reinstall.

[Skill instructions](skills/morse/SKILL.md) · [Worker roles](skills/morse/references/routing.md) · [Brief format](skills/morse/references/workers.md) · [Model settings](skills/morse/scripts/worker-models.conf)
