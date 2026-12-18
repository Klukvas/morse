"""Prepare the selected checkout without committing or publishing."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import morse


def prepare(root, branch, base):
    root = root.resolve(strict=True)
    policy = morse.profile(root)
    morse.require(
        policy["known"] and policy["workers"], "configure the workspace first"
    )
    for item in (branch, base):
        morse.require(
            item
            and not item.startswith("-")
            and morse.git(root, "check-ref-format", "--branch", item) == item,
            "invalid branch",
        )
    morse.require(branch != base, "use a feature branch")
    current = morse.git(root, "branch", "--show-current")
    morse.require(
        current and not morse.git(root, "status", "--porcelain"),
        "need clean checkout on a branch",
    )
    morse.require(
        not morse.git(root, "ls-files", "--", ".claude/plans"),
        "plans directory is tracked",
    )
    morse.git(
        root,
        "fetch",
        "--quiet",
        "origin",
        f"refs/heads/{base}:refs/remotes/origin/{base}",
    )
    if current != branch:
        if morse.git(root, "branch", "--list", branch):
            morse.git(root, "switch", "--quiet", branch)
        else:
            morse.git(
                root, "switch", "--quiet", "--no-track", "-c", branch, "origin/" + base
            )
    morse.require(morse.profile(root) == policy, "profile changed on switch")
    exclude = Path(policy["common"]) / "info/exclude"
    morse.require(
        not exclude.is_symlink() and exclude.parent == exclude.parent.resolve(),
        "unsafe exclude path",
    )
    probe = ["git", "-C", str(root), "check-ignore", "-q", ".claude/plans/morse-check"]
    if subprocess.run(probe, check=False).returncode == 1:
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a") as out:
            out.write("\n/.claude/plans/\n")
    subprocess.run(probe, check=True)
    print(
        json.dumps(
            {
                "profile": policy["mode"],
                "branch": branch,
                "stage": policy["stage"],
                "head": morse.git(root, "rev-parse", "HEAD"),
                "base": base,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("branch")
    parser.add_argument("base")
    opts = parser.parse_args()
    try:
        prepare(opts.repo, opts.branch, opts.base)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print("Setup stopped:", err, file=sys.stderr)
        sys.exit(64)
