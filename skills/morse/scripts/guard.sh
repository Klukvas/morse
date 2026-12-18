#!/usr/bin/env bash
if ! python3 -I -B "$(dirname "$0")/guard.py"; then
  printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"Morse guard unavailable"}}'
fi
