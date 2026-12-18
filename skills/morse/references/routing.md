# Routing

Use primary for planning, implementation and all checks. Only dev may use an explicitly configured fallback outside Work. All checks including design, browser, simulator, reviewer opinions, diagnostics, deployment inspection and QA require primary even when quota is exhausted. Stop and report the gap. Do not retry on a different provider or hand the task back to the dispatcher.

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

At intake check model availability with `python3 -I "$M/check_models.py" --primary-only`. Omit the option for profiles with fallback. Report missing models or stale lists once. Preserve owner overrides.
