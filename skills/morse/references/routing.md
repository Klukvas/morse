# Routing

Dispatch every role with `auto`. The launcher picks the worker from the profile's ordered `workers` list:

| Profile | medium / high effort | low effort |
|---|---|---|
| Work | claude | claude |
| Pet | codex, cursor, claude | cursor, codex, claude |
| Custom | as listed | as listed |

The next worker starts only after a confirmed quota message and a clean restoration. A failure, timeout, signal, bad verdict or scope violation never switches provider. `PRIMARY_WORKER` is ignored with a warning. A value outside the profile is refused. Cursor runs audit and review in its read-only mode. Its other roles run unsandboxed: only the checkout is checked and restored, not files elsewhere or network effects. Name a worker only for a deliberate choice inside the profile. It runs alone, without failover. When the chain is exhausted stop and report each reset time. Never hand the task back to the dispatcher.

| Role | Scope | Effort for low / medium / high complexity |
|---|---|---|
| audit | planning, extra opinions, deploy inspection | medium / high / high for planning, low / medium / high for review |
| dev | implementation and fixes | low / medium / high |
| verify | scope and stage checks | low / medium / high |
| review | independent review | low / medium / high |
| design | UI Audit and visual comparison | medium / medium / high |
| live | exercise actual flows | medium / medium / high |
| ui-audit | standalone read-only report | medium / medium / high |
| qa | tests only | low / medium / medium |

Risk areas are high. Raise effort one step after a failure, cap at high. Scripts handle setup, integration and shipping. The main session handles dispatch and decisions. Package sessions coordinate at medium effort and pass implementation and testing to workers. Never silently transfer coding work to it. Return only verdicts, a short failure excerpt and evidence paths.

At intake check model availability with `python3 -I "$M/check_models.py" --workers claude`. List the profile's workers separated by commas. Report missing models or stale lists once. Preserve owner overrides.
