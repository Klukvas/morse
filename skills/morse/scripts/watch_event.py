"""Optional, local event sink. No commands, raw reports, credentials or prompts are logged."""

import datetime
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)
PR = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9][0-9]*")
VERDICT = re.compile(
    r"(?im)^\s*(?:[-#>*\x60 ]*)VERDICT[*\x60 ]*:[ *\x60]*(approve[-_ ]with[-_ ]changes|reject|fail(?:ed)?|pass(?:ed)?|approve)\b"
)


def read_head(path, size):
    if not path or not os.path.isabs(path):
        return ""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                return os.read(fd, size).decode("utf-8", "replace")
        finally:
            os.close(fd)
    except OSError:
        pass
    return ""


def session(pid):
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if UUID.fullmatch(sid):
        return sid
    try:
        rows = subprocess.check_output(
            ["/bin/ps", "-ax", "-o", "pid=,ppid="], timeout=0.35, text=True
        )
        parents = dict(
            row.split() for row in rows.splitlines() if len(row.split()) == 2
        )
        for _ in range(20):
            pid = parents.get(pid)
            if not pid or pid in ("0", "1"):
                break
            raw = read_head(
                str(Path.home() / ".claude" / "sessions" / (pid + ".json")), 16384
            )
            if raw:
                record = json.loads(raw)
                sid = record.get("sessionId", "")
                if record.get("pid") == int(pid) and UUID.fullmatch(sid):
                    return sid
    except (ValueError, TypeError, OSError, subprocess.SubprocessError, AttributeError):
        pass
    return ""


def clean(text, limit=100):
    return "".join(c for c in text if c.isprintable())[:limit]


def tokens(repo, pid, now):
    # A wrapper-specific brief path prevents matching another concurrent run in the same repo.
    try:
        db = Path.home() / ".codex" / "state_5.sqlite"
        if not db.is_file():
            return None
        with closing(
            sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.08)
        ) as conn:
            rows = conn.execute(
                """SELECT tokens_used FROM threads
                WHERE source='exec' AND cwd=? AND created_at>=? AND updated_at>=?
                AND instr(first_user_message,?)>0 LIMIT 2""",
                (repo, now - 86400, now - 300, "/factory/brief-" + pid + ".md"),
            ).fetchall()
            if len(rows) == 1 and type(rows[0][0]) is int and rows[0][0] > 0:
                return rows[0][0]
    except (OSError, sqlite3.Error):
        pass
    return None


def log():
    (
        kind,
        run,
        pid,
        repo,
        phase,
        code,
        worker,
        role,
        effort,
        brief,
        out,
        model,
        stage,
        branch,
        url,
        only,
    ) = sys.argv[1:]
    now = time.time()
    path = Path(repo)
    project = path.name
    for p in path.parents:
        if p.name == "worktrees" and p.parent.name == ".claude":
            project = p.parent.parent.name
            break
    event = {
        "v": 1,
        "ts": now,
        "kind": kind,
        "run": run,
        "pid": int(pid),
        "project": clean(project),
        "workspace": clean(path.name),
        "event": phase,
        "session": session(pid),
    }
    for key, field, pattern in (
        ("MORSE_TASK", "task_id", r"MORSE-[0-9a-f]{16}"),
        ("MORSE_PACKAGE", "package_id", r"[a-zA-Z0-9_-]{1,48}"),
        ("MORSE_ATTEMPT", "attempt", r"[0-9]{1,6}"),
    ):
        value = os.environ.get(key, "main" if field == "package_id" else "")
        if re.fullmatch(pattern, value):
            event[field] = int(value) if field == "attempt" else value
    if phase in ("end", "worker_return"):
        event["exit"] = int(code)
    if kind == "worker":
        event.update(
            worker=worker,
            role=role,
            effort=effort,
            model=clean(model) if worker != "cursor" or phase != "start" else "",
        )
        if phase == "start":
            spec = read_head(brief, 16384)
            plan = re.search(r"(?im)^\s*(?:\*\*)?PLAN\s*:.*?([\w.-]+)-plan\.md\b", spec)
            if not plan:
                plan = re.search(r"(?im)/plans/([\w.-]+)-plan\.md\b", spec)
            if plan:
                event["plan"] = clean(plan[1])
            event["fix"] = bool(re.search(r"(?im)^\s*[*# -]*FIX THESE\s*:", spec))
            if role == "verify" and re.search(
                r"(?im)^(?:ROLE|PHASE|LENS|YOUR SCOPE):.*\b(?:QA|live test)\b", spec
            ):
                event["lens"] = "qa"
            if role == "audit":
                tag = " ".join(
                    re.findall(r"(?im)^(?:ROLE|YOUR SCOPE|LENS|PHASE):.{0,150}", spec)
                )
                event["lens"] = next(
                    (
                        name
                        for pattern, name in [
                            (r"secur|безопас", "security"),
                            (r"architect|архитект", "architecture"),
                            (r"testability", "testability"),
                            (r"plan council|planner|планирован", "plan"),
                            (r"correct|коррект", "correctness"),
                            (r"\bQA\b|coverage", "qa"),
                            (r"convention|simpl|style", "style"),
                            (r"review|ревью", "review"),
                        ]
                        if re.search(pattern, tag, re.IGNORECASE)
                    ),
                    "audit",
                )
        if phase == "end" and worker == "codex" and code != "75":
            measured = tokens(repo, pid, now)
            if measured:
                event["tokens"] = measured
        if phase == "end" and code == "0":
            report = read_head(out, 65536).partition("--- files touched")[0]
            m = VERDICT.search(report)
            if m:
                verdict = m[1].lower().replace("_", "-").replace(" ", "-")
                event["verdict"] = {"failed": "fail", "passed": "pass"}.get(
                    verdict, verdict
                )
            for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
                count = len(
                    re.findall(r"(?im)^\s*(?:[-*#>\d.)\s]*)\[" + level + r"\]", report)
                )
                if count:
                    event[level.lower()] = count
    else:
        event.update(stage=stage, branch=clean(branch), package=only == "1")
        if PR.fullmatch(url):
            event["url"] = url
    root = Path.home() / ".local/state/agents-watch/factory"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        return
    target = root / (datetime.date.fromtimestamp(now).isoformat() + ".jsonl")
    fd = os.open(
        target,
        os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
        0o600,
    )
    try:
        info = os.fstat(fd)
        if (
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
        ):
            raw = (
                json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
            ).encode()
            if len(raw) <= 4096:
                os.write(fd, raw)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        log()
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        subprocess.SubprocessError,
    ):
        sys.exit(0)
