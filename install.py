#!/usr/bin/env python3
"""Install the skill for this user. Optional permission hook is explicit and backed up."""

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = Path.home() / ".claude"
DEST = BASE / "skills/morse"
CONFIG = Path.home() / ".config/morse/profiles.json"
SETTINGS = BASE / "settings.json"
GUARD = "~/.claude/skills/morse/scripts/guard.sh"


def install(hook):
    if DEST.exists() or DEST.is_symlink():
        raise SystemExit("Skill already installed. No files replaced.")
    if hook:
        if SETTINGS.is_symlink():
            raise SystemExit("Refusing to overwrite a linked settings file")
        settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
        entries = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
        if not any(
            h.get("command") == GUARD
            for entry in entries
            for h in entry.get("hooks", [])
        ):
            entries.append(
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": GUARD, "timeout": 5}],
                }
            )
    DEST.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        ROOT / "skills/morse",
        DEST,
        ignore=shutil.ignore_patterns(".limits", "__pycache__", "*.pyc"),
    )
    if not CONFIG.exists():
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with CONFIG.open("x") as stream:
            stream.write("[]\n")
    if hook:
        if SETTINGS.exists():
            fd, name = tempfile.mkstemp(prefix="settings.before-morse.", dir=BASE)
            os.close(fd)
            shutil.copyfile(SETTINGS, name)
            print("Backup:", name)
        with tempfile.NamedTemporaryFile(mode="w", dir=BASE, delete=False) as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(f.name, SETTINGS)
    print("Installed:", DEST)
    print("Select trusted roots in", CONFIG)
    print("Guard:", GUARD if hook else "not installed. Keep manual release disabled.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--hook", action="store_true")
    install(parser.parse_args().hook)
