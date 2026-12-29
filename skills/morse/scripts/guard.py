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
import shelltext


def output(action, reason):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": action,
            "permissionDecisionReason": "Morse · " + reason,
        }
    }


# These commands only use the names they are given. They never run them.
NAME_ONLY = set(
    "cd grep egrep fgrep rg ls cat head tail wc diff cmp stat file du tree find uniq jq"
    " cut sed mkdir rmdir rm touch chmod test [ [[ realpath basename dirname echo printf"
    " pwd true fi done".split()
)
GIT_NAME_ONLY = set(
    "status log diff show add rm mv checkout switch restore branch grep blame ls-files"
    " ls-tree rev-parse cat-file merge-base commit push merge".split()
)
# Words that may stand in front of the command itself.
LEADING = {"env", "time", "if", "then", "else", "elif", "do", "while", "until", "!", "{"}
# Options that make one of these commands run a program.
RUNS_ARGUMENT = ("-exec", "-ok", "--pre", "-O", "--op", "--exec", "--rec", "--ext", "--host")


def uses_names_only(segment):
    words = list(segment)
    while words and (words[0] in LEADING or re.match(r"\w+=", words[0])):
        words.pop(0)
    # The rest of a redirection such as 2>&1 has no command.
    if not words or words[0].isdigit() or words[0] == "}":
        return True
    if any(word.startswith(RUNS_ARGUMENT) for word in words):
        return False
    program, *args = words
    if program != "git":
        return program in NAME_ONLY
    while args[:1] == ["-C"]:
        args = args[2:]
    return bool(args) and args[0] in GIT_NAME_ONLY


def runs_deploy(segments, command):
    """False only if every part of the command surely treats deploy as a file or a branch."""
    return "`" in command or not all(map(uses_names_only, segments))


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
    session = Path(event.get("cwd") or os.getcwd())
    uncertain = bool(
        re.search(r"\bGIT_(?:DIR|WORK_TREE|COMMON_DIR|CONFIG\w*)=", command)
    )
    command = shelltext.without_data(command)
    # Quoted paths, chained commands and multiple -C flags.
    parser = shlex.shlex(
        command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()"
    )
    parser.whitespace_split = True
    parser.commenters = ""
    segments, separators = [[]], []
    for token in parser:
        if re.fullmatch(r"[;&|()]+", token):
            segments.append([])
            separators.append(token)
        else:
            segments[-1].append(token)
    variables = shelltext.plain_variables(command, segments, separators)
    folders, is_lost = shelltext.possible_folders(
        segments, separators, session.resolve(), variables
    )
    uncertain |= is_lost
    actions = []
    for segment, current in zip(segments, folders):
        if not segment or segment[0] == "cd":
            continue
        for i, word in enumerate(segment):
            name = Path(word).name
            if name not in ("git", "gh", "deploy", "ship.sh", "integrate.sh"):
                continue
            args = segment[i + 1 :]
            targets = current
            while args and args[0].startswith("-"):
                flag = args.pop(0)
                if flag == "-C" and args:
                    targets = shelltext.enter(targets, args.pop(0), variables)
                elif flag.startswith("-C") and len(flag) > 2:
                    targets = shelltext.enter(targets, flag[2:], variables)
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
                    actions.append((verb, targets, rewrite, hard, forced, args))
            elif name == "gh" and args[:2] in (
                ["pr", "merge"],
                ["pr", "create"],
                ["release", "create"],
            ):
                actions.append((" ".join(args[:2]), targets, False, False, False, args))
            elif name == "deploy" and runs_deploy(segments, command):
                actions.append((name, targets, False, False, False, args))
    if not actions:
        if re.search(r"\bgit\s+(?:commit|push|merge(?!-(?:base|tree)(?![\w-])))\b", command):
            return output(ask, "Review the nested Git command before continuing.")
        return
    needs = []
    cache = {}

    def trusted(path):
        if path not in cache:
            cache[path] = pet(path)
        return cache[path]

    for verb, targets, rewrite, hard, forced, args in actions:
        autonomous = (
            not uncertain
            and all(map(trusted, targets))
            and trusted(session)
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
