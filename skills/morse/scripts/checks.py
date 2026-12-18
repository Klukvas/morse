"""Release evidence belongs to a task, package, checkout, branch and exact Git tree."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROLES = ("verify", "review", "design", "live")
UI_EXT = {
    ".tsx",
    ".jsx",
    ".vue",
    ".svelte",
    ".astro",
    ".html",
    ".htm",
    ".scss",
    ".css",
    ".sass",
    ".less",
    ".styl",
    ".xib",
    ".storyboard",
    ".xaml",
    ".hbs",
    ".liquid",
    ".ejs",
    ".twig",
    ".razor",
    ".cshtml",
    ".mdx",
    ".qml",
    ".svg",
    ".png",
    ".jpg",
    ".webp",
    ".avif",
    ".woff",
    ".woff2",
    ".ttf",
}
UI_DIR = re.compile(
    r"(?:^|/)(?:ui|views?|screens?|templates?|pages?|components?|widgets?|themes?|design-system|styles?|storefront|web|dashboard|admin|frontend|client|layouts?|assets|locales?|i18n|translations|messages)(?:/|$)",
    re.IGNORECASE,
)
UI_CODE = re.compile(
    rb"SwiftUI|UIKit|AppKit|@Composable|androidx\.compose|Flutter|package:flutter/|React\.createElement|from [\"'](?:react|vue|lit)|<\w+[^>]*\bclass(?:Name)?=|document\.(?:createElement|querySelector)|\.innerHTML\s*=|<\s*(?:html|button|form|input|section|div|nav|header|main)\b"
)
EXCLUDE = re.compile(
    r"(^|/)(?:__tests__|tests?|fixtures|__mocks__|e2e|node_modules|docs)(?:/|$)|\.(?:spec|test|stories)\.",
    re.IGNORECASE,
)


def git(repo, *args, env=None):
    return (
        subprocess.check_output(["git", "-C", str(repo), *args], env=env, timeout=90)
        .decode()
        .rstrip("\n")
    )


def base(repo, explicit=None):
    names = [explicit] if explicit else []
    if not explicit:
        try:
            default = git(
                repo, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"
            )
        except subprocess.CalledProcessError:
            default = None
        names = [default, "origin/main", "origin/master", "main", "master", "HEAD"]
    for name in names:
        if not name or name.startswith("-"):
            continue
        try:
            return git(repo, "rev-parse", "--verify", "--quiet", name + "^{commit}")
        except subprocess.CalledProcessError:
            continue
    raise ValueError("specify a valid base revision")


def candidate(repo, origin):
    # Compute the tree a commit would contain without touching the actual index or object store.
    repo = Path(repo).resolve()
    head = git(repo, "rev-parse", "HEAD")
    branch = git(repo, "branch", "--show-current")
    if not branch or git(repo, "ls-files", "-u"):
        raise ValueError("resolve conflicts and use a named branch before verification")
    fork = git(repo, "merge-base", origin, head)
    with tempfile.TemporaryDirectory(prefix="morse-tree-") as tmp:
        objects = Path(tmp) / "objects"
        objects.mkdir()
        original = git(
            repo, "rev-parse", "--path-format=absolute", "--git-path", "objects"
        )
        env = dict(
            os.environ,
            GIT_INDEX_FILE=str(Path(tmp) / "index"),
            GIT_OBJECT_DIRECTORY=str(objects),
            GIT_ALTERNATE_OBJECT_DIRECTORIES=original,
        )

        def run(*args):
            return git(repo, *args, env=env)

        run("read-tree", head)
        changed = git(repo, "diff", "--no-renames", "--name-only", "-z", head)
        untracked = git(repo, "ls-files", "-z", "--others", "--exclude-standard")
        if changed or untracked:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "update-index",
                    "--add",
                    "--remove",
                    "-z",
                    "--stdin",
                ],
                input=(changed + untracked).encode(),
                env=env,
                timeout=90,
                check=True,
            )

        tree = run("write-tree")
        paths = (
            run("diff", "--no-renames", "--name-only", "-z", fork, tree)
            .strip("\0")
            .split("\0")
        )
        paths = [p for p in paths if p]
        ui = []
        for name in paths:
            p = repo / name
            if EXCLUDE.search(name):
                continue
            if (
                p.suffix.lower() in UI_EXT
                or (
                    UI_DIR.search(name)
                    and p.suffix.lower()
                    in (
                        ".ts",
                        ".js",
                        ".mjs",
                        ".cjs",
                        ".swift",
                        ".dart",
                        ".kt",
                        ".java",
                        ".xml",
                        ".cs",
                        ".json",
                        ".po",
                        ".strings",
                        ".gif",
                        ".jpeg",
                        ".ico",
                        ".otf",
                        ".styl",
                        ".erb",
                        ".php",
                        ".jinja",
                        ".py",
                        ".rb",
                        ".rs",
                        ".go",
                    )
                    and not (
                        p.suffix.lower()
                        in (".go", ".rs", ".py", ".rb", ".java", ".php")
                        and not re.search(
                            r"(?:^|/)(?:ui|views?|screens?|templates?|components?|widgets?|layouts?)/",
                            name,
                            re.IGNORECASE,
                        )
                    )
                )
                or re.search(
                    r"(View|Screen|Window|Activity|Fragment|Dialog|Layout)\.(swift|kt|java|dart|cs)$",
                    name,
                )
            ):
                ui.append(name)
            elif p.suffix.lower() in (
                ".swift",
                ".kt",
                ".dart",
                ".ts",
                ".js",
                ".mjs",
                ".py",
                ".php",
                ".rb",
                ".go",
                ".xml",
                ".java",
                ".rs",
            ):
                diff = run(
                    "diff",
                    "--no-ext-diff",
                    "--no-textconv",
                    "-U2",
                    fork,
                    tree,
                    "--",
                    name,
                )
                if UI_CODE.search(diff.encode()):
                    ui.append(name)
    return {"tree": tree, "branch": branch, "checkout": str(repo), "base": origin}, ui


def describe(repo, data, entry):
    stamp, paths = candidate(repo, data["base"])
    is_ui = bool(paths or entry.get("ui") or data.get("ui"))
    required = ["verify", "review"] + (["design"] if is_ui else []) + ["live"]
    receipts = entry.get("passes", {}) if entry.get("stamp") == stamp else {}
    passed = [r for r in required if receipts.get(r)]
    return {
        "stamp": stamp,
        "ui": paths,
        "required": required,
        "passed": passed,
        "missing": [r for r in required if r not in passed],
    }


def start(repo, data, entry, role, attempt, pid):
    info = describe(repo, data, entry)
    if entry.get("stamp") != info["stamp"]:
        entry.update(stamp=info["stamp"], passes={}, checks={})
    if role == "design":
        entry["ui"] = True
    if role != "verify" and "verify" not in info["passed"]:
        raise ValueError("verify the current revision first")
    if role == "live" and any(r != "live" for r in info["missing"]):
        raise ValueError("complete review and any design checks before live QA")
    if role == "verify":
        entry.update(passes={}, checks={})
    if role in ("design", "review"):
        entry["passes"].pop("live", None)
        entry["checks"].pop("live", None)
    entry["passes"].pop(role, None)
    entry["checks"][role] = [attempt, int(pid)]


def finish(repo, data, entry, role, attempt, pid, report, folder):
    if role not in ROLES or entry.get("checks", {}).get(role) != [
        int(attempt),
        int(pid),
    ]:
        raise ValueError("unknown or superseded check")
    info = describe(repo, data, entry)
    if entry["stamp"] != info["stamp"]:
        raise ValueError("checkout changed during verification")
    text = Path(report).read_text()
    results = re.findall(
        r"^VERDICT:[ \t]*([^\n]*)$", text, re.MULTILINE | re.IGNORECASE
    )
    if (
        len(results) != 1
        or results[0].strip().upper() != "PASS"
        or re.search(r"\[(?:CRITICAL|HIGH|BLOCKER)\]", text, re.IGNORECASE)
    ):
        raise ValueError("missing, conflicting or failing verdict")
    if not re.search(r"^EVIDENCE:[ \t]*\S.+$", text, re.MULTILINE):
        raise ValueError("missing check evidence")
    if role in ("verify", "review") and re.search(r"^UI: YES$", text, re.MULTILINE):
        entry["ui"] = True
    if role == "design":
        for label in ("SYSTEM", "INTERACTION", "ACCESSIBILITY", "SLOP", "VISUAL"):
            if re.findall("^" + label + r": ([^\n]*)$", text, re.MULTILINE) != ["PASS"]:
                raise ValueError("incomplete design evidence: " + label)
        audit = json.loads((Path(folder) / "scan.json").read_text())
        if audit["incomplete"] or (
            audit["flagged"]
            and not re.search(r"^EXCEPTIONS: \S.{10,}$", text, re.MULTILINE)
        ):
            raise ValueError("incomplete scan or unexplained design findings")
        if not re.search(r"^COMPARISON: \S.{8,}$", text, re.MULTILINE):
            raise ValueError("missing before/after comparison")
        from visual import validate

        validate(
            Path(folder) / "images",
            audit["web"],
            bool(re.search(r"^BASELINE: NEW$", text, re.MULTILINE)),
        )
    del entry["checks"][role]
    entry["passes"][role] = {
        "attempt": int(attempt),
        "digest": hashlib.sha256(text.encode()).hexdigest(),
    }


def release(repo, data, entry):
    info = describe(repo, data, entry)
    if info["missing"]:
        raise ValueError("required checks: " + ", ".join(info["missing"]))
    return info["stamp"]


def committed(repo, entry):
    approved = entry["approved_tree"]
    if (
        git(repo, "rev-parse", "HEAD^{tree}") != approved["tree"]
        or git(repo, "branch", "--show-current") != approved["branch"]
        or git(repo, "status", "--porcelain")
    ):
        raise ValueError("committed revision differs from approved content")
    return git(repo, "rev-parse", "HEAD")
