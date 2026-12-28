#!/usr/bin/env python3
"""Local policy and durable checkpoints for a single task and its packages."""

import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import report

CONFIG = Path.home() / ".config/morse/profiles.json"
STATE = Path.home() / ".local/state/morse"
DEFAULT = {"mode": "work", "workers": [], "stage": "manual", "auto_ship": False}
BUDGET = {"S": 16, "M": 48, "L": 112}
WORKERS = ("codex", "cursor", "claude")
LEGACY_WORKERS = (["primary"], ["primary", "fallback"])
ACTIONS = ("worker", "integrate", "package", "ship")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=120 if args[0] in ("fetch", "switch", "status") else 4,
    ).rstrip("\n")


def rules():
    if not CONFIG.exists():
        return []
    require(
        not CONFIG.is_symlink()
        and CONFIG.stat().st_uid == os.getuid()
        and not CONFIG.stat().st_mode & 0o022,
        "unsafe profile file",
    )
    data = json.loads(CONFIG.read_text())
    require(isinstance(data, list), "profiles must be a list")
    result = []
    for row in data:
        root = Path(row["root"]).expanduser()
        require(
            root.is_absolute() and root.resolve() not in (Path("/"), Path.home()),
            "use an explicit workspace root",
        )
        mode = row["mode"]
        require(mode in ("work", "pet", "custom"), "invalid mode")
        workers = row.get("workers", [])
        require(
            isinstance(workers, list)
            and all(w in WORKERS for w in workers)
            and len(set(workers)) == len(workers),
            "workers must be an ordered list of codex, cursor, claude "
            "(primary and fallback are no longer supported)",
        )
        require(mode != "work" or workers in ([], ["claude"]), "work allows only claude")
        require(isinstance(row.get("prod_dirs", []), list), "invalid stage directories")
        require(
            not set(row)
            - {"root", "mode", "workers", "prod_dirs", "stage", "budget", "notes"},
            "unknown profile key",
        )
        result.append((root.resolve(), row))
    return result


def chain(p, request, effort):
    """Order the workers for one dispatch. No request can leave the profile's list."""
    allowed = p["workers"]
    require(allowed, "no worker configured for this workspace")
    forced = os.environ.get("PRIMARY_WORKER")
    require(
        not forced or forced in allowed, "PRIMARY_WORKER is outside workspace policy"
    )
    if request not in ("auto", "primary"):
        require(request in allowed, "worker disabled by workspace policy")
        return [request]
    if p["mode"] == "pet" and effort == "low" and "cursor" in allowed:
        return ["cursor"] + [w for w in allowed if w != "cursor"]
    return allowed


def only_workers_renamed(old, new):
    """Tasks opened before workers were named individually continue under the current list."""
    return (
        old.get("workers") in LEGACY_WORKERS
        and bool(new["workers"])
        and {**old, "workers": new["workers"]} == new
    )


def locate(path, rows):
    matches = [(r, d) for r, d in rows if path.is_relative_to(r)]
    if not matches:
        return None
    strict = [pair for pair in matches if pair[1]["mode"] == "work"]
    choices = strict or matches
    longest = max(len(r.parts) for r, d in choices)
    found = [pair for pair in choices if len(pair[0].parts) == longest]
    require(len(found) == 1, "ambiguous profile roots")
    return found[0]


def profile(repo):
    require(
        not any(
            k in os.environ
            for k in (
                "GIT_DIR",
                "GIT_WORK_TREE",
                "GIT_COMMON_DIR",
                "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY",
                "GIT_NAMESPACE",
            )
        ),
        "unset Git location overrides",
    )
    repo = Path(repo).resolve(strict=True)
    require(
        repo == Path(git(repo, "rev-parse", "--show-toplevel")).resolve(),
        "use repository root",
    )
    common = Path(
        git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    ).resolve(strict=True)
    gitdir = Path(git(repo, "rev-parse", "--absolute-git-dir")).resolve(strict=True)
    rows = rules()
    pair = locate(repo, rows)
    result = dict(DEFAULT, common=str(common), known=False, budget=BUDGET)
    if not pair or any(
        locate(p, rows) != pair for p in (gitdir, common, common.parent)
    ):
        return result
    root, row = pair
    require(
        common.name == ".git" and gitdir.is_relative_to(common),
        "unsupported repository layout",
    )
    require(
        Path(git(common.parent, "rev-parse", "--show-toplevel")).resolve()
        == common.parent,
        "unverified main checkout",
    )
    mode = row["mode"]
    limits = {**BUDGET, **row.get("budget", {})}
    require(
        set(limits) == set(BUDGET)
        and all(type(i) is int and i > 0 for i in limits.values()),
        "invalid budget",
    )
    result.update(
        mode=mode,
        workers=row.get("workers", []),
        auto_ship=mode == "pet",
        known=True,
        budget=limits,
        notes=str(row.get("notes", "")),
    )
    if mode == "pet":
        stage = row.get(
            "stage",
            "prod"
            if any(
                p in row.get("prod_dirs", [])
                for p in common.parent.relative_to(root).parts
            )
            else "dev",
        )
        # A linked checkout inherits the stage of its main checkout.
        file = common.parent / "CLAUDE.md"
        if file.is_file() and not file.is_symlink():
            flags = re.findall(r"(?im)^\s*Stage:\s*(dev|prod)\s*$", file.read_text())
            require(len(flags) <= 1, "conflicting Stage overrides")
            if flags:
                stage = flags[0].lower()
        require(stage in ("dev", "prod"), "invalid stage")
        result.update(stage=stage)
    return result


def update(cmd, repo, args):
    p = profile(repo)
    if cmd == "profile":
        return p
    if cmd == "chain":
        return " ".join(chain(p, *args))
    if cmd == "begin":
        size, *rest = args
        ui = "--ui" in rest
        rest = [r for r in rest if r != "--ui"]
        if len(rest) > 1:
            raise ValueError("begin REPO S|M|L [BASE] [--ui]")
        origin = checks.base(repo, rest[0] if rest else None)
        require(size in BUDGET, "size must be S/M/L")
        task = "MORSE-" + secrets.token_hex(8)
    else:
        task = os.environ.get("MORSE_TASK", "")
    package = os.environ.get("MORSE_PACKAGE", "main")
    require(re.fullmatch(r"MORSE-[0-9a-f]{16}", task), "set MORSE_TASK from begin")
    require(re.fullmatch("[a-zA-Z0-9_-]{1,48}", package), "invalid package")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(
        not STATE.is_symlink() and STATE.stat().st_uid == os.getuid(),
        "unsafe state directory",
    )
    path = STATE / (task + ".json")
    with (STATE / (task + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if cmd == "begin":
            require(not path.exists(), "task already exists")
            data = {
                "task": task,
                "policy": p,
                "size": size,
                "base": origin,
                "ui": ui,
                "limit": p["budget"][size],
                "used": 0,
                "packages": {},
                "log": [],
            }
        else:
            data = json.loads(path.read_text())
            if cmd == "status":
                return data
            require(
                "base" in data,
                "legacy task: reconcile existing work before starting new checks",
            )
            if only_workers_renamed(data["policy"], p):
                data["log"].append(
                    {
                        "ts": int(time.time()),
                        "phase": "workers_renamed",
                        "from": data["policy"]["workers"],
                        "to": p["workers"],
                    }
                )
                data["policy"] = p
            require(
                data["policy"] == p, "repository or profile changed, reconcile first"
            )
        entry = data["packages"].setdefault(package, {"runs": 0})
        if cmd == "checks":
            return checks.describe(repo, data, entry)
        if cmd == "assert-base":
            require(
                git(repo, "rev-parse", "--verify", "refs/remotes/origin/" + args[0])
                == data["base"],
                "base moved, reconcile and reverify on the current base",
            )
            return True
        if cmd == "assert-index":
            require(
                entry.get("pid") == int(args[0])
                and entry.get("pending") in ("ship", "package"),
                "missing delivery",
            )
            require(
                git(repo, "write-tree") == entry["approved_tree"]["tree"],
                "staged files differ from checked tree",
            )
            return True
        if cmd == "refresh":
            require(
                not data.get("shipped")
                and not any(e.get("pending") for e in data["packages"].values()),
                "reconcile pending delivery first",
            )
            require(
                package == "main" and len(args) == 1,
                "refresh from main with origin/base",
            )
            data["base"] = checks.base(repo, args[0])
            for item in data["packages"].values():
                item.update(passes={}, checks={})
                item.pop("package_head", None)
            phase = "refresh"
        elif cmd == "finish":
            checks.finish(repo, data, entry, *args)
            phase = args[0] + "_passed"
        elif cmd == "reserve":
            action, choice, stage, pid, *params = args
            require(action in ACTIONS, "unknown action")
            require(not entry.get("pending"), "reconcile pending delivery before retry")
            require(not data.get("shipped"), "task already shipped")
            if action == "worker":
                require(choice in p["workers"], "worker disabled by workspace policy")
                require(data["used"] < data["limit"], "task dispatch limit reached")
                role = params[0] if params else "dev"
                if role in checks.ROLES:
                    checks.start(repo, data, entry, role, entry["runs"] + 1, pid)
                data["used"] += 1
            else:
                require(
                    p["auto_ship"] and stage == p["stage"],
                    "Pet only, stage must match profile",
                )
                require(
                    (action == "package") == (package != "main"), "wrong delivery scope"
                )
                require(
                    not any(
                        e.get("pending")
                        and (action != "package" or e["pending"] != "package")
                        for e in data["packages"].values()
                    ),
                    "delivery in progress",
                )
                if action in ("ship", "package"):
                    entry["approved_tree"] = checks.release(repo, data, entry)
                    if params:
                        ref = "refs/remotes/origin/" + params[0]
                        require(
                            git(repo, "rev-parse", "--verify", ref) == data["base"],
                            "delivery base differs from the checked base, refresh and reverify",
                        )
                else:
                    for branch in params:
                        head = git(repo, "rev-parse", "refs/heads/" + branch)
                        require(
                            any(
                                e.get("package_head") == head
                                for name, e in data["packages"].items()
                                if name != "main"
                            ),
                            "unverified package " + branch,
                        )
                    entry.update(passes={}, checks={})
                entry["pending"] = action
                entry["pid"] = int(pid)
            entry["runs"] += 1
            phase = role if action == "worker" else action
        elif cmd == "mark":
            phase, pid = args
            require(
                phase
                in (
                    "commit",
                    "push",
                    "merge",
                    "deploy",
                    "rollback",
                    "integrate",
                    "done",
                    "ci_red",
                ),
                "invalid checkpoint",
            )
            require(
                entry.get("pid") == int(pid) and entry.get("pending"),
                "wrong delivery process",
            )
            if phase == "push" or (phase == "done" and entry["pending"] == "package"):
                verified = checks.committed(repo, entry)
                if phase == "done":
                    entry["package_head"] = verified
            if phase in ("done", "ci_red"):
                if phase == "done" and entry["pending"] == "ship":
                    data["shipped"] = True
                del entry["pending"], entry["pid"]
        elif cmd == "reconcile":
            result, sha = args
            require(entry.get("pending"), "no pending action")
            require(
                result in ("retry-safe", "delivered"), "verify remote effects first"
            )
            require(sha == git(repo, "rev-parse", "HEAD"), "checkout moved")
            try:
                os.kill(entry["pid"], 0)
            except ProcessLookupError:
                pass
            else:
                raise ValueError("delivery still running")
            if result == "delivered" and entry["pending"] == "ship":
                data["shipped"] = True
            if result == "retry-safe":
                require(
                    entry.get("last") not in ("merge", "deploy", "rollback"),
                    "inspect release manually",
                )
            del entry["pending"], entry["pid"]
            phase = result
        elif cmd == "checkpoint":
            (phase,) = args
            require(
                phase
                in (
                    "plan",
                    "implement",
                    "inspect",
                    "design",
                    "verify",
                    "review",
                    "qa",
                    "deliver",
                    "approved",
                    "blocked",
                    "reported",
                ),
                "invalid phase",
            )
        else:
            require(cmd == "begin", "unknown command")
            phase = "intake"
        if cmd != "checkpoint":
            entry["last"] = phase
        data["log"].append(
            {
                "ts": int(time.time()),
                "package": package,
                "attempt": entry["runs"],
                "phase": phase,
                "head": git(repo, "rev-parse", "HEAD"),
            }
        )
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False) + "\n")
        temp.replace(path)
        if cmd == "reserve":
            return entry["runs"]
        return {
            "task": task,
            "profile": p["mode"],
            "stage": p["stage"],
            "workers": p["workers"],
            "phase": phase,
            "remaining": data["limit"] - data["used"],
        }


if __name__ == "__main__":
    os.umask(0o077)
    try:
        command, directory, *args = sys.argv[1:]
        print(json.dumps(update(command, directory, args), ensure_ascii=False))
    except report.Unreadable as error:
        print("Morse:", error, file=sys.stderr)
        sys.exit(67)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        subprocess.SubprocessError,
    ) as error:
        print("Morse:", error, file=sys.stderr)
        sys.exit(64)
