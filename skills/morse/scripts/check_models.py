#!/usr/bin/env python3
"""Check worker models against local availability."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CONF = SKILL_DIR / "scripts" / "worker-models.conf"
CACHE = SKILL_DIR / ".limits" / "cursor-models.txt"
CODEX_CACHE = Path.home() / ".codex" / "models_cache.json"
CACHE_TTL_SECONDS = 24 * 3600
LIST_TIMEOUT_SECONDS = 60
STALE_CODEX_LIST_SECONDS = 7 * 24 * 3600
VERSION = re.compile(r"(?<![a-z])(\d+(?:[.-]\d+)*)(?![a-z\d])")
WORKERS = ("codex", "cursor", "claude")
CONF_LINE = re.compile(r'^(\w+)="\$\{\w+:-([^}]*)\}"')


def read_conf():
    values = {}
    for line in CONF.read_text().splitlines():
        match = CONF_LINE.match(line.strip())
        if match:
            values[match.group(1)] = os.environ.get(match.group(1)) or match.group(2)
    return values


def cursor_models(refresh):
    fresh = CACHE.exists() and time.time() - CACHE.stat().st_mtime < CACHE_TTL_SECONDS
    if not fresh or refresh:
        try:
            result = subprocess.run(
                ["cursor-agent", "--list-models"],
                capture_output=True,
                text=True,
                timeout=LIST_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            print(
                f"STALE-LIST cursor: could not list models ({error.__class__.__name__})"
            )
            return None
        names = [
            line.split(" - ")[0].strip()
            for line in result.stdout.splitlines()
            if " - " in line
        ]
        if not names:
            print("STALE-LIST cursor: empty model list (logged out or no quota?)")
            return None
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text("\n".join(names) + "\n")
    return [n for n in CACHE.read_text().split() if n]


def codex_models():
    try:
        data = json.loads(CODEX_CACHE.read_text())
    except (OSError, ValueError):
        print(
            "STALE-LIST codex: no readable ~/.codex/models_cache.json (run codex once)"
        )
        return None
    if time.time() - CODEX_CACHE.stat().st_mtime > STALE_CODEX_LIST_SECONDS:
        print(
            "STALE-LIST codex: model list older than 7 days — run codex once to refresh it"
        )
    return [m.get("slug") for m in data.get("models", []) if m.get("slug")]


def version_key(text):
    return tuple(int(part) for part in re.split(r"[.-]", text))


def newer_versions(model, offered):
    """Models with the same name shape (version digits aside) and a higher version."""
    match = VERSION.search(model)
    if not match:
        return []
    shape = model[: match.start()] + "{v}" + model[match.end() :]
    found = []
    for other in offered:
        other_match = VERSION.search(other)
        if not other_match:
            continue
        if other[: other_match.start()] + "{v}" + other[other_match.end() :] != shape:
            continue
        if version_key(other_match.group(1)) > version_key(match.group(1)):
            found.append(other)
    return sorted(
        found, key=lambda name: version_key(VERSION.search(name).group(1)), reverse=True
    )


def check(tool, key, model, offered):
    if offered is None or not model or model == "auto":
        return False
    if model not in offered:
        print(
            f"MISSING {tool} {key}={model}: not listed; "
            f"update scripts/worker-models.conf"
        )
        return True
    newer = newer_versions(model, offered)
    if newer:
        print(f"NEWER {tool} {key}={model}: newer available: {', '.join(newer[:3])}")
        return True
    print(f"OK {tool} {key}={model}")
    return False


def main(argv):
    if len(argv) == 4 and argv[1] == "--available" and argv[2] == "cursor":
        if argv[3] == "auto":
            return 0
        if not CACHE.exists():
            return 2
        return 0 if argv[3] in CACHE.read_text().split() else 1
    conf = read_conf()
    workers = WORKERS
    if "--workers" in argv:
        workers = argv[argv.index("--workers") + 1 :][:1]
        workers = workers[0].split(",") if workers else []
        if not workers or set(workers) - set(WORKERS):
            print("usage: check_models.py [--refresh] [--workers codex,cursor,claude]")
            return 64
    notable = False
    if "codex" in workers and conf.get("CODEX_MODEL"):
        codex = codex_models()
        notable |= codex is None
        notable |= check("codex", "CODEX_MODEL", conf["CODEX_MODEL"], codex)
    if "cursor" in workers and any(
        k.startswith("CURSOR_") and v and v != "auto" for k, v in conf.items()
    ):
        cursor = cursor_models("--refresh" in argv)
        notable |= cursor is None
        for key in sorted(k for k in conf if k.startswith("CURSOR_")):
            notable |= check("cursor", key, conf.get(key), cursor)
    if "claude" in workers:
        print(f"OK claude CLAUDE_MODEL={conf.get('CLAUDE_MODEL') or 'CLI default'}")
    return 3 if notable else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
