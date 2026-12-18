#!/usr/bin/env python3
"""Pre-tool hook for direct shell Git operations. Never issues allow decisions."""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import morse


def output(action, reason):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": action,
            "permissionDecisionReason": "Morse · " + reason,
        }
    }


def pet(path):
    try:
        top = Path(morse.git(path, "rev-parse", "--show-toplevel"))
        return morse.profile(top)["auto_ship"]
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        subprocess.SubprocessError,
    ):
        return False


def decide(event):
    command = event["tool_input"]["command"]
    if not re.search(r"\b(?:git|gh|deploy|ship\.sh|integrate\.sh)\b", command):
        return
    mode = event.get("permission_mode", "default")
    ask = "ask" if mode in ("default", "acceptEdits", "auto") else "deny"
    cwd = Path(event.get("cwd") or os.getcwd()).resolve()
    # Quoted paths, chained commands and multiple -C flags.
    parser = shlex.shlex(
        command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()"
    )
    parser.whitespace_split = True
    parser.commenters = ""
    segments = [[]]
    for token in parser:
        if re.fullmatch(r"[;&|()]+", token):
            segments.append([])
        else:
            segments[-1].append(token)
    actions = []
    uncertain = bool(
        re.search(r"\bGIT_(?:DIR|WORK_TREE|COMMON_DIR|CONFIG\w*)=", command)
    )
    for segment in segments:
        if not segment:
            continue
        if segment[0] == "cd":
            cwd = (cwd / os.path.expanduser(segment[-1])).resolve()
            continue
        for i, word in enumerate(segment):
            name = Path(word).name
            if name not in ("git", "gh", "deploy", "ship.sh", "integrate.sh"):
                continue
            args = segment[i + 1 :]
            target = cwd
            while args and args[0].startswith("-"):
                flag = args.pop(0)
                if flag == "-C" and args:
                    target = (target / os.path.expanduser(args.pop(0))).resolve()
                elif flag.startswith("-C") and len(flag) > 2:
                    target = (target / os.path.expanduser(flag[2:])).resolve()
                elif flag in (
                    "-c",
                    "--git-dir",
                    "--work-tree",
                    "--config-env",
                    "--namespace",
                ):
                    if args:
                        args.pop(0)
                    uncertain |= flag != "-c"
                elif flag.startswith(("--git-dir=", "--work-tree=")):
                    uncertain = True
            verb = args[0] if args else ""
            if name == "git" and verb in (
                "commit",
                "push",
                "merge",
                "filter-repo",
                "filter-branch",
                "reset",
                "branch",
                "tag",
                "commit-tree",
                "update-ref",
            ):
                rewrite = verb in ("filter-repo", "filter-branch")
                hard = (verb == "reset" and "--hard" in args) or (
                    verb == "branch" and "-D" in args
                )
                forced = verb == "push" and any(
                    a.startswith(("--force", "+", ":"))
                    or a in ("-f", "-d", "--delete", "--mirror")
                    for a in args
                )
                if (
                    verb in ("commit", "push", "merge", "commit-tree", "update-ref")
                    or rewrite
                    or hard
                ):
                    actions.append((verb, target, rewrite, hard, forced, args))
            elif name == "gh" and args[:2] in (
                ["pr", "merge"],
                ["pr", "create"],
                ["release", "create"],
            ):
                actions.append((" ".join(args[:2]), target, False, False, False, args))
            elif name == "deploy":
                actions.append((name, target, False, False, False, args))
    if not actions:
        if re.search(r"\bgit\s+(?:commit|push|merge)\b", command):
            return output(ask, "Review the nested Git command before continuing.")
        return
    needs = []
    cache = {}

    def trusted(path):
        if path not in cache:
            cache[path] = pet(path)
        return cache[path]

    for verb, target, rewrite, hard, forced, args in actions:
        autonomous = (
            not uncertain
            and trusted(target)
            and trusted(Path(event.get("cwd") or os.getcwd()))
        )
        if (
            rewrite
            or (
                forced
                and (
                    not autonomous
                    or any(re.search(r"(^|[:/+])(main|master)$", a) for a in args)
                    or "--mirror" in args
                    or len(args) < 4
                )
            )
            or not autonomous
        ):
            needs.append(verb)
    if needs:
        if len(actions) > 1:
            return output("deny", "Request approval for each Git operation separately.")
        return output(
            ask, f"Manual mode requires separate approval for {needs[0]}."
        )


if __name__ == "__main__":
    try:
        decision = decide(json.load(sys.stdin))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        subprocess.SubprocessError,
    ):
        decision = output("deny", "Could not verify the Git command.")
    if decision:
        print(json.dumps(decision, ensure_ascii=False))
