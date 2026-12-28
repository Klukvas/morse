"""Track worker edits and restore original dirty files without following symlinks."""

import fnmatch
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

PROTECTED = (
    ".env",
    ".env.*",
    ".github",
    ".gitlab-ci.yml",
    ".circleci",
    ".claude",
    ".git",
    "CLAUDE.md",
    "AGENTS.md",
    "AGENTS.override.md",
    ".cursor",
    ".codex",
    ".morse",
)


def git(*args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def dirty():
    parts = iter(
        git("status", "--porcelain=v1", "-z", "--untracked-files=all")
        .decode()
        .split("\0")
    )
    for entry in parts:
        if not entry:
            continue
        yield entry[3:]
        if entry[0] in "RC":
            yield next(parts)


def protected(key):
    return key.startswith("<git>/") or any(
        fnmatch.fnmatchcase(item, p) for item in Path(key).parts for p in PROTECTED
    )


def files():
    paths = set(dirty())
    paths.update(
        # Nested worktrees and repos show up as "dir/" entries; they are not repo state and are not regular files.
        filter(
            lambda item: item and not item.endswith("/"),
            git(
                "ls-files",
                "-z",
                "--others",
                "--ignored",
                "--exclude-standard",
                "--",
                ":(glob)**/.env",
                ":(glob)**/.env.*",
                ":(glob)**/.claude/**",
                ":(glob)**/.github/**",
                ":(exclude,glob)**/.claude/worktrees/**",
                # Installed dependencies ship their own .github/.env files; they are not repo state.
                ":(exclude,glob)**/node_modules/**",
            )
            .decode()
            .split("\0"),
        )
    )
    for name in ("config", "hooks", "info/exclude"):
        loc = common / name
        for path in loc.rglob("*") if loc.is_dir() else [loc]:
            if path.is_file() or path.is_symlink():
                paths.add("<git>/" + str(path.relative_to(common)))
    return paths


def location(key):
    if key.startswith("<git>/"):
        base, rel = common, key[6:]
    else:
        base, rel = root, key
    p = base / rel
    if not p.is_relative_to(base) or p.parent.resolve() != p.parent:
        raise ValueError("unsafe parent path")
    return p


def describe(p, store=False):
    if p.is_symlink():
        return ["link", os.readlink(p)]
    if not p.exists():
        return None
    if not p.is_file():
        raise ValueError("unsupported file type")
    content = p.read_bytes()
    sha = hashlib.sha256(content).hexdigest()
    if store:
        (state / sha).write_bytes(content)
    return ["file", sha, stat.S_IMODE(p.stat().st_mode)]


def identity():
    return [
        git("rev-parse", "HEAD").decode(),
        git("rev-parse", "--abbrev-ref", "HEAD").decode(),
    ]


def main(cmd):
    data = state / "state.json"
    if cmd == "save":
        before = {key: describe(location(key), True) for key in files()}
        data.write_text(json.dumps([identity(), before]))
        (state / "index").write_bytes(git("ls-files", "--stage", "-z"))
        return
    head, before = json.loads(data.read_text())
    if head != identity():
        raise ValueError("branch or HEAD changed, manual reconciliation required")
    current = files()
    touched = [
        k
        for k in sorted(current | before.keys())
        if k not in before
        or describe(location(k)) != before[k]
        or (k not in current and not protected(k))
    ]
    index_changed = (state / "index").read_bytes() != git("ls-files", "--stage", "-z")
    if cmd == "check":
        denied = [k for k in touched if protected(k)]
        if index_changed:
            denied.append("<index>")
        print(json.dumps({"touched": touched, "protected": denied}))
        return
    if cmd != "restore" or index_changed:
        raise ValueError("index changed, saved snapshot needs manual reconciliation")
    for key in touched:
        p = location(key)
        info = before.get(key)
        if p.is_symlink() or p.is_file():
            p.unlink()
        if info:
            p.parent.mkdir(parents=True, exist_ok=True)
            if info[0] == "link":
                p.symlink_to(info[1])
            else:
                with p.open("xb") as file:
                    file.write((state / info[1]).read_bytes())
                p.chmod(info[2])
        elif (
            key not in before
            and not key.startswith("<git>/")
            and git("--literal-pathspecs", "ls-files", "-z", "--", key)
        ):
            git("--literal-pathspecs", "restore", "--worktree", "--", key)
    print(json.dumps({"restored": touched}))


if __name__ == "__main__":
    cmd, repo, folder = sys.argv[1:]
    root = Path(repo).resolve()
    state = Path(folder)
    common = Path(
        git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()
    ).resolve()
    main(cmd)
