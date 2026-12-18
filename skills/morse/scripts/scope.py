"""Validate literal ownership and reviewed paths, including deletions."""

import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath


def validate(repo, name, directory=False):
    if not isinstance(name, str) or not name or not name.isprintable():
        raise ValueError("use printable literal paths")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts or str(path) != name:
        raise ValueError("paths must be canonical, relative and non-empty")
    if any(
        p in (".git", ".claude", ".github", ".circleci", ".gitlab-ci.yml")
        or p == ".env"
        or p.startswith(".env.")
        for p in path.parts
    ):
        raise ValueError("protected path")
    target = repo / name
    if target.parent.resolve() != target.parent or (target.is_symlink() and directory):
        raise ValueError("symlink traversal")
    if target.is_dir() and not directory:
        raise ValueError("list individual files")


def owned(repo, role, brief):
    if role in ("audit", "verify", "review", "design", "live", "ui-audit"):
        return []
    matches = re.findall(r"^OWNED PATHS:[ \t]*(.*)$", brief.read_text(), re.MULTILINE)
    if len(matches) != 1:
        raise ValueError("write roles need one OWNED PATHS JSON array")
    names = json.loads(matches[0])
    if not isinstance(names, list) or not names:
        raise ValueError("empty ownership list")
    for item in names:
        if not isinstance(item, str):
            raise TypeError("expected path string")
        validate(repo, item.removesuffix("/"), item.endswith("/"))
    return names


def check(repo, role, brief, changes=None):
    names = owned(repo, role, brief)
    if changes is None:
        return
    delta = json.load(sys.stdin)
    illegal = set(delta["protected"])
    for path in delta["touched"]:
        if not any(
            path == n or (n.endswith("/") and path.startswith(n)) for n in names
        ):
            illegal.add(path)
    if illegal:
        raise ValueError("outside scope: " + ", ".join(sorted(illegal)))


def reviewed(repo, file):
    paths = file.read_text().splitlines()
    if not paths:
        raise ValueError("no reviewed files")
    for path in paths:
        validate(repo, path)
    print("\n".join(sorted(set(paths))))


def within(repo, file, *diff):
    paths = set(file.read_text().splitlines())
    output = subprocess.check_output(
        ["git", "-C", str(repo), "diff", "--no-renames", "--name-only", "-z", *diff]
    )
    unexpected = set(output.decode().split("\0")) - {""} - paths
    if unexpected:
        raise ValueError("unreviewed paths: " + ", ".join(sorted(unexpected)))


if __name__ == "__main__":
    try:
        cmd, root, *args = sys.argv[1:]
        repo = Path(root).resolve()
        if cmd == "reviewed":
            reviewed(repo, Path(args[0]))
        elif cmd == "within":
            within(repo, Path(args[0]), *args[1:])
        else:
            check(repo, args[0], Path(args[1]), cmd == "check" or None)
    except (ValueError, TypeError, OSError, subprocess.CalledProcessError) as err:
        print("Scope:", err, file=sys.stderr)
        sys.exit(65)
