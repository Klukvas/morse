"""Recognize a CLI's own quota message and print when the quota returns (epoch seconds)."""

import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_BACKOFF_SECONDS = 3600
MAX_BLOCK_SECONDS = 31 * 86400
MAX_WRAPPED_LINES = 3

# Complete messages, matched in full. A phrase inside a report, code or tool output is never quota:
# a missed message costs one ordinary failure, a false one reverts good work and blocks the provider.
RESET = (
    r"resets (?:[A-Z][a-z]{2} \d{1,2}(?:, \d{4})? at )?\d{1,2}(?::\d{2})? ?[ap]m"
    r"(?: \([A-Za-z_/+-]+\))?(?:\. Switch to another model to continue\.?)?"
)
ADVICE = (
    r"(?:run )?/usage-credits [^·]{1,100}|contact your admin[^·]{0,60}"
    r"|out of usage credits"
)
TAIL = rf"(?: · (?:{RESET}|{ADVICE}))*"
CLAUDE = "|".join(
    (
        rf"You['’]ve hit your (?:[\w'’-]+ ){{0,4}}limit{TAIL}",
        rf"You['’]re out of (?:extra usage|usage credits){TAIL}",
        r"Your org is out of usage(?: · (?:add funds to continue|contact your admin))?",
        r"(?:Your organization|The organization you['’]re using) is out of usage credits"
        r" for Claude Code(?: · (?:Add credits|Ask your billing team to add credits"
        r"|Whoever manages its billing can add credits))?",
        r"Credit balance is too low",
        r"Claude AI usage limit reached\|\d{10}",
        r"(?:API Error: )?(?:\d{3} )?(?:\{.{0,200}\"message\": ?\")?"
        r"You have reached your specified API usage limits\. You will regain access on"
        r" \d{4}-\d{2}-\d{2} at \d{2}:\d{2} UTC\.?(?:\".{0,200}\})?",
    )
)
CODEX = (
    r"ERROR: (?:You['’]ve hit your usage limit(?: for [^.]{1,60})?\.(?: .{1,300})?"
    r"|Quota exceeded\. Check your plan and billing details\."
    r"|Your workspace is out of credits\. .{1,120}|You hit your spend cap set .{1,120})"
)
# What codex prints after its final error.
CODEX_TRAILER = (
    r"tokens used|[\d,. ]+|session id: \S+|\d{4}-\d\d-\d\dT\S+Z +(?:ERROR|WARN) .*"
    r"|Warning: no last agent message.*"
)
CURSOR = (
    r"(?:[A-Za-z]{1,30}: )?You['’]ve hit your usage limit\b.{0,300}"
    r" Your usage limits will reset when your monthly cycle ends on \d{1,2}/\d{1,2}/\d{4}\.?"
)
CLOCK = r"(\d{1,2})(?::(\d{2}))? ?([AaPp])[Mm]"
DATE = r"([A-Z][a-z]{2}) (\d{1,2})(?:st|nd|rd|th)?(?:, (\d{4}))?,?(?: at)? "


def clock(match, first):
    hour, minute, half = match.group(first, first + 1, first + 2)
    return int(hour) % 12 + (12 if half in "Pp" else 0), int(minute or 0)


def zone(text):
    found = re.search(r"\(([A-Za-z_]+(?:/[A-Za-z_+-]+)*)\)", text)
    try:
        return ZoneInfo(found[1]) if found else None
    except (ValueError, OSError, KeyError):
        return None


def reset_time(text, now):
    today = datetime.fromtimestamp(now, zone(text))
    found = re.search(r"(?:try again at|resets) " + DATE + CLOCK, text)
    if found:
        hour, minute = clock(found, 4)
        day = today.replace(
            year=int(found[3] or today.year),
            month=datetime.strptime(found[1], "%b").month,
            day=int(found[2]),
            hour=hour,
            minute=minute,
            second=0,
        )
        # Without a year a December message can point to January.
        if not found[3] and day < today - timedelta(days=1):
            day = day.replace(year=day.year + 1)
        return day.timestamp()
    found = re.search(r"(?:try again at|resets)(?: at)? " + CLOCK, text)
    if found:
        hour, minute = clock(found, 1)
        day = today.replace(hour=hour, minute=minute, second=0)
        return (day if day > today else day + timedelta(days=1)).timestamp()
    found = re.search(r"try again in ([0-9a-z ,]+)", text)
    if found:
        units = {"day": 86400, "hour": 3600, "minute": 60}
        parts = re.findall(r"(\d+) (day|hour|minute)", found[1])
        return now + sum(int(count) * units[unit] for count, unit in parts)
    found = re.search(r"cycle ends on (\d{1,2})/(\d{1,2})/(\d{4})", text)
    if found:
        month, day, year = map(int, found.groups())
        return datetime(year, month, day).timestamp()
    found = re.search(r"regain access on (\S+) at (\d\d:\d\d) UTC", text)
    if found:
        return datetime.fromisoformat(f"{found[1]}T{found[2]}+00:00").timestamp()
    found = re.search(r"limit reached\|(\d{10})$", text)
    return int(found[1]) if found else 0


def message(worker, status, stdout, stderr):
    """Return the CLI's complete quota message, or None."""
    if worker == "codex":
        # Stderr also carries the session log, so the error must be the last event of a failed run.
        lines = [line.strip() for line in stderr.splitlines() if line.strip()]
        while lines and re.fullmatch(CODEX_TRAILER, lines[-1]):
            lines.pop()
        if status and lines and not stdout.strip() and re.fullmatch(CODEX, lines[-1]):
            return lines[-1]
        return None
    if worker == "claude":
        # The message replaces the report. The caller rules out an exit 0 with edited files.
        streams, pattern = [stdout], CLAUDE
    else:
        streams, pattern = ([stdout, stderr] if status else []), CURSOR
    for stream in streams:
        lines = [line.strip() for line in stream.splitlines() if line.strip()]
        whole = " ".join(lines)
        if len(lines) <= MAX_WRAPPED_LINES and re.fullmatch(pattern, whole):
            return whole
    return None


def blocked_until(worker, status, stdout, stderr, now):
    """Return the reset time, or None when the run did not end with a quota message."""
    text = message(worker, status, stdout, stderr)
    if text is None:
        return None
    try:
        reset = reset_time(text, now)
    except ValueError:
        reset = 0
    if reset <= now:
        reset = now + DEFAULT_BACKOFF_SECONDS
    # Capped so a forged message cannot block a worker for long.
    return int(min(reset, now + MAX_BLOCK_SECONDS))


def read(path):
    file = Path(path)
    return file.read_text(errors="replace") if file.exists() else ""


if __name__ == "__main__":
    name, code, out, err = sys.argv[1:]
    until = blocked_until(name, int(code), read(out), read(err), int(time.time()))
    if until is None:
        sys.exit(1)
    print(until)
