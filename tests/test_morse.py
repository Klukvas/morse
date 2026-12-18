"""Offline regression tests with disposable repositories and fake external tools."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "skills/morse/scripts"


class Morse(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name).resolve()
        self.bin = home / "bin"
        shutil.copytree(SRC, self.bin)
        (self.bin / "run-worker.sh").rename(self.bin / "simulate.sh")
        self.env = {
            "HOME": str(home),
            "PATH": str(self.bin) + ":/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Tester",
            "GIT_COMMITTER_NAME": "Tester",
            "GIT_AUTHOR_EMAIL": "test@example.org",
            "GIT_COMMITTER_EMAIL": "test@example.org",
            "GIT_ALLOW_PROTOCOL": "file",
            "TMPDIR": str(home),
        }
        self.config = home / ".config/morse/profiles.json"
        self.config.parent.mkdir(parents=True)
        self.rules = [
            {
                "root": str(home / k),
                "mode": k,
                "workers": ["primary"] + (["fallback"] if k == "pet" else []),
                "prod_dirs": ["live"],
            }
            for k in ("work", "pet", "custom")
        ]
        self.configure()
        self.mock(
            "codex",
            r"""
while [[ $# -gt 0 ]]; do
  case $1 in -C) cd "$2" || exit 1; shift 2 ;; -o) out=$2; shift 2 ;; *) shift ;; esac
done
[[ $GIT_ALLOW_PROTOCOL == none ]] || exit 8
case "$TEST" in
  ok) echo ok > "file a" ;;
  scope) echo bad > other; echo bad > "file a" ;;
  secret) echo bad > deep/nest/.env ;;
  link) rm -f "file a"; ln -s "$HOME/victim" "file a"; exit 1 ;;
  commit) git commit --allow-empty -qm forbidden && exit 7 ;;
  quota) echo "usage limit reached"; exit 1 ;;
esac
if [[ $TEST == fail ]]; then echo "VERDICT: FAIL" > "$out"; exit 0; fi
echo "VERDICT: PASS" > "$out"
echo "EVIDENCE: isolated fixture" >> "$out"
if [[ $TEST == visual ]]; then
  cp "$HOME/"*.png "$MORSE_EVIDENCE/images/"
  printf '%s\n' 'VISUAL: PASS' 'SYSTEM: PASS' 'INTERACTION: PASS' 'ACCESSIBILITY: PASS' 'SLOP: PASS' 'COMPARISON: label updated, controls aligned' >> "$out"
fi
""",
        )
        self.mock("sleep", "exit 0")
        self.mock("cursor-agent", 'echo "VERDICT: PASS"')
        self.mock(
            "gh",
            r"""
case "$*" in
  "pr view"*mergeCommit*) if [[ $TEST == queue ]]; then echo OPEN; else echo "MERGED $(git rev-parse HEAD) $(git rev-parse feat) main"; fi ;;
  "pr view"*headRefOid*) echo "$(git rev-parse HEAD) main OPEN" ;;
  "pr view"*) echo https://github.com/example/demo/pull/1 ;;
  "pr checks"*--json*) if [[ $TEST == empty ]]; then echo false; else echo true; fi ;;
  "pr checks"*) case $TEST in none) echo "no checks reported"; exit 1 ;; red) exit 1 ;; *) echo pass ;; esac ;;
  "pr merge"*) [[ $TEST == queue ]] && exit 0; touch "$HOME/merged"; git checkout -q main && git merge -q --ff-only feat && git push -q origin main ;;
  *) exit 88 ;;
esac
""",
        )
        self.message = home / "message"
        self.message.write_text("fix: sample")
        self.reviewed = home / "paths"
        self.reviewed.write_text("file a\n")
        self.brief = home / "brief"
        self.brief.write_text('OWNED PATHS: ["file a"]\n')
        self.n = 0

    def configure(self):
        self.config.write_text(json.dumps(self.rules))
        self.config.chmod(0o600)

    def mock(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o700)

    def call(self, *args, code=0, stdin=None):
        p = subprocess.run(
            args,
            cwd=self.home,
            env=self.env,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        self.assertEqual(p.returncode, code, (args, p.stdout, p.stderr))
        return p.stdout

    def git(self, *args):
        return self.call("git", "-C", self.repo, *args).strip()

    def ctl(self, cmd, *args, code=0):
        s = self.call(
            "python3", "-I", self.bin / "morse.py", cmd, self.repo, *args, code=code
        )
        return json.loads(s) if s else None

    def init(self, mode="pet"):
        self.repo = self.home / mode / "small repo"
        self.repo.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        (self.repo / "file a").write_text("initial")
        (self.repo / ".gitignore").write_text(".env\n")
        self.git("add", "--", "file a", ".gitignore")
        self.git("commit", "-qm", "initial")
        self.git("init", "--bare", "-q", self.home / "origin")
        self.git("remote", "add", "origin", self.home / "origin")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-qb", "feat")
        self.env["MORSE_TASK"] = self.ctl("begin", "S")["task"]

    def guard(self, cmd, want, cwd=None, mode="default"):
        event = {
            "tool_input": {"command": cmd},
            "cwd": str(cwd or self.repo),
            "permission_mode": mode,
        }
        result = self.call(self.bin / "guard.sh", stdin=json.dumps(event))
        got = (
            json.loads(result)["hookSpecificOutput"]["permissionDecision"]
            if result
            else None
        )
        self.assertEqual(got, want, cmd)

    def worker(self, test="", role="dev", code=0, who="primary"):
        self.n += 1
        self.env["TEST"] = test
        return self.call(
            self.bin / "simulate.sh",
            who,
            role,
            self.repo,
            self.brief,
            self.home / f"out{self.n}",
            code=code,
        )

    def ship(self, stage="dev", code=0, extra=()):
        return self.call(
            self.bin / "ship.sh",
            "--repo",
            self.repo,
            "--branch",
            "feat",
            "--stage",
            stage,
            "--message-file",
            self.message,
            "--files-from",
            self.reviewed,
            *extra,
            code=code,
        )

    def edit(self):
        (self.repo / "file a").write_text("updated")

    def green(self):
        for role in ("verify", "review", "live"):
            self.worker(role=role)

    def test_work(self):
        self.init("work")
        self.worker("ok")
        self.worker(who="fallback", code=64)
        self.ship(code=64)
        self.call(self.bin / "integrate.sh", self.repo, "dev", "feat", "main", code=64)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "main"))
        for cmd in (
            "git commit -m ok",
            "git push",
            "git -c a.b=x commit --amend",
            f'git -C "{self.repo}" push',
            "/usr/bin/git push",
            "git merge feat",
            "gh pr merge 2",
        ):
            self.guard(cmd, "ask")
        self.guard("git commit", "ask", mode="auto")
        for mode in ("dontAsk", "bypassPermissions"):
            self.guard("git commit", "deny", mode=mode)
        self.guard("git status", None)
        self.guard("git commit && git push", "deny")
        self.guard("git push", "ask", self.home / "pet")

    def test_queue(self):
        self.init("pet/live")
        self.edit()
        self.green()
        self.env["TEST"] = "queue"
        out = self.ship("prod", 1)
        self.assertNotIn("MERGED", out)
        self.assertEqual(self.ctl("status")["packages"]["main"]["pending"], "ship")
        self.ship("prod", 64)

    def test_setup(self):
        self.init("work")
        self.call(
            "python3", "-I", "-B", self.bin / "setup.py", self.repo, "new", "main"
        )
        self.assertEqual(self.git("branch", "--show-current"), "new")
        self.assertEqual(
            self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main")
        )
        self.git("check-ignore", "-q", ".claude/plans/test")
        self.worker("commit")
        self.assertEqual(
            self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main")
        )

    def test_recovery(self):
        self.init()
        self.green()
        self.ctl("reserve", "ship", "-", "dev", "2000000000")
        self.ctl("mark", "push", "2000000000")
        self.ship(code=64)
        self.ctl("reconcile", "retry-safe", self.git("rev-parse", "HEAD"))
        self.edit()
        self.green()
        self.assertIn("MERGED", self.ship())

    def test_install(self):
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir()
        settings.write_text('{"other":42}')
        installer = SRC.parents[2] / "install.py"
        self.call("python3", installer, "--hook")
        result = json.loads(settings.read_text())
        self.assertEqual(result["other"], 42)
        self.assertEqual(len(result["hooks"]["PreToolUse"]), 1)
        self.assertTrue((settings.parent / "skills/morse/scripts/guard.sh").exists())
        self.call("python3", installer, "--hook", code=1)
        self.assertEqual(json.loads(settings.read_text()), result)

    def test_preflight(self):
        self.init()
        self.edit()
        for phase in ("verify", "review", "design", "qa", "approved"):
            self.ctl("checkpoint", phase)
        self.ship(code=64)
        self.worker("fail", "verify", 66)
        self.worker(role="review", code=64)
        self.worker(role="verify")
        self.worker(role="live", code=64)
        self.worker(role="review")
        self.ship(code=64)
        self.worker(role="live")
        self.assertEqual(self.ctl("checks")["missing"], [])
        (self.repo / "file a").write_text("different")
        self.ship(code=64)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "main"))

    def test_checks_only_primary(self):
        self.init()
        for role in ("verify", "audit", "review", "design", "qa", "live"):
            self.worker(role=role, code=64, who="fallback")

    def test_design_gate(self):
        self.init()
        (self.repo / "Settings.tsx").write_text("<button>Save</button>")
        self.reviewed.write_text("Settings.tsx\n")
        self.assertIn("design", self.ctl("checks")["required"])
        self.worker(role="verify")
        self.worker(role="review")
        self.worker(role="live", code=64)
        self.worker(role="design", code=66)
        self.ship(code=64)
        import struct
        import zlib

        def chunk(name, buf):
            return (
                struct.pack(">I", len(buf))
                + name
                + buf
                + struct.pack(">I", zlib.crc32(name + buf))
            )

        for phase in ("before", "after"):
            for name, w in (("mobile", 390), ("desktop", 1440)):
                raw = (b"\0" + b"\xff" * w) * 400
                png = (
                    b"\x89PNG\r\n\x1a\n"
                    + chunk(b"IHDR", struct.pack(">IIBBBBB", w, 400, 8, 0, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw))
                    + chunk(b"IEND", b"")
                )
                (self.home / f"{phase}-{name}.png").write_bytes(png)
        self.worker("visual", "design")
        self.worker(role="live")
        self.assertIn("MERGED", self.ship())

    def test_auto_chain(self):
        self.init()
        self.edit()
        script = self.bin / "check.sh"
        script.write_text(script.read_text().replace("run-worker.sh", "simulate.sh"))
        run = self.call(script, self.repo, self.brief, self.home / "logs")
        self.assertIn("VERIFIED", run)
        self.assertNotIn("CHECK design", run)
        self.assertEqual(self.ctl("checks")["missing"], [])
        (self.repo / "components").mkdir()
        (self.repo / "components" / "Modal.tsx").write_text("<div>Hi</div>")
        run = self.call(script, self.repo, self.brief, self.home / "logs2", code=66)
        self.assertIn("CHECK design", run)
        self.assertNotIn("CHECK live", run)
        self.assertIn("design", self.ctl("checks")["missing"])
        logs = list((self.home / ".local/state/agents-watch/factory").glob("*.jsonl"))
        self.assertTrue(any("design_required" in file.read_text() for file in logs))

    def test_standalone(self):
        self.init("work")
        self.worker(role="ui-audit")
        self.assertEqual(self.ctl("checks")["passed"], [])
        self.worker("ok", "ui-audit", 65)
        self.assertEqual((self.repo / "file a").read_text(), "initial")

    def test_scanner(self):
        self.init()
        scan = self.bin / "slop/scan.mjs"

        def inspect(code):
            return json.loads(
                self.call(
                    "node", scan, "--root", self.repo, "--strict", "--json", code=code
                )
            )

        admin = self.repo / "admin"
        admin.mkdir()
        (admin / "Page.tsx").write_text('<section className="blur-3xl">Test</section>')
        self.assertEqual(inspect(0)["results"][0]["kind"], "app")
        (admin / "pricing.tsx").write_text("<input />")
        self.assertEqual([r["kind"] for r in inspect(0)["results"]], ["app"])
        cfg = self.repo / ".ai-slop.json"
        cfg.write_text(
            json.dumps(
                {
                    "scopes": [
                        {"name": "admin", "kind": "app", "paths": ["admin"]},
                        {"name": "client-{*}", "paths": ["clients/*/src"]},
                    ]
                }
            )
        )
        self.call("node", scan, "--root", self.repo, "--scope", "admin", "--strict")
        self.call("node", scan, "--root", self.repo, "--strict", code=2)
        cfg.write_text(json.dumps({"softBudget": 0}))
        self.assertEqual(inspect(1)["softBudget"], 0)
        cfg.write_text(
            json.dumps(
                {
                    "scopes": [
                        {"name": "a", "kind": "app", "paths": ["admin", "missing"]}
                    ]
                }
            )
        )
        partial = inspect(2)["results"][0]
        self.assertTrue(partial["incomplete"])
        self.assertFalse(partial["isPass"])
        cfg.write_text(json.dumps({"scopes": [{"name": "a", "paths": ["../outside"]}]}))
        self.call("node", scan, "--root", self.repo, "--strict", code=2)

    def test_unverified_package(self):
        self.init()
        self.git("branch", "pkg")
        self.call(self.bin / "integrate.sh", self.repo, "dev", "feat", "pkg", code=64)
        self.assertNotIn("pending", self.ctl("status")["packages"]["main"])

    def test_changed_branch(self):
        self.init()
        self.edit()
        self.green()
        self.git("checkout", "-qb", "new")
        self.assertIn("verify", self.ctl("checks")["missing"])
        self.git("checkout", "-q", "feat")
        self.ctl("refresh", "origin/main")
        self.assertIn("review", self.ctl("checks")["missing"])

    def test_custom(self):
        self.init("custom")
        self.worker("ok")
        self.ship(code=64)
        self.guard("git push", "ask")

    def test_unknown(self):
        self.init("unknown")
        self.assertFalse(self.ctl("profile")["known"])
        self.worker(code=64)
        self.ship(code=64)
        self.guard("git commit", "ask")

    def test_linked_worktree(self):
        self.init("work")
        original = self.repo
        link = self.home / "pet" / "linked"
        self.git("worktree", "add", "-q", "-b", "topic", link)
        self.repo = link
        self.assertFalse(self.ctl("profile")["known"])
        self.guard("git push", "ask")
        self.worker(code=64)
        alias = link.parent / "symlink"
        alias.symlink_to(original)
        self.repo = alias
        self.assertEqual(self.ctl("profile")["mode"], "work")
        self.ship(code=64)

    def test_profile_drift(self):
        self.init("pet/live")
        self.assertEqual(self.ctl("profile")["stage"], "prod")
        self.edit()
        self.ship("dev", 64)
        (self.repo / "CLAUDE.md").write_text("Stage: dev\n")
        self.ship("dev", 64)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "main"))

    def test_scope_and_restore(self):
        self.init()
        self.edit()
        self.worker("scope", code=65)
        self.assertEqual((self.repo / "file a").read_text(), "updated")
        self.assertFalse((self.repo / "other").exists())
        self.worker("ok", "verify", 65)
        self.worker("ok", "audit", 65)
        self.worker("ok")
        self.assertEqual((self.repo / "file a").read_text(), "ok\n")
        self.brief.write_text('OWNED PATHS: ["../x"]')
        self.worker(code=64)
        self.brief.write_text("no ownership")
        self.worker(code=64)

    def test_protected(self):
        self.init()
        secret = self.repo / "deep/nest/.env"
        secret.parent.mkdir(parents=True)
        secret.write_text("original")
        self.worker("secret", code=65)
        self.assertEqual(secret.read_text(), "original")
        victim = self.home / "victim"
        victim.write_text("safe")
        self.edit()
        self.worker("link", code=1)
        self.assertEqual(victim.read_text(), "safe")
        self.assertEqual((self.repo / "file a").read_text(), "updated")

    def test_budget(self):
        self.rules[1]["budget"] = {"S": 1}
        self.configure()
        self.init()
        self.worker("ok")
        self.env["MORSE_PACKAGE"] = "next"
        self.worker(code=64)
        self.assertEqual(self.ctl("status")["used"], 1)

    def test_quota_and_journal(self):
        self.init()
        self.worker("quota", code=75)
        self.worker("ok", code=75)
        self.worker(who="fallback")
        events = list((self.home / ".local/state/agents-watch/factory").glob("*.jsonl"))
        self.assertTrue(events)
        rows = [json.loads(line) for line in events[0].read_text().splitlines()]
        self.assertEqual(rows[-1]["task_id"], self.env["MORSE_TASK"])
        self.assertEqual(rows[-1]["attempt"], 3)
        self.assertNotIn("OWNED PATHS", events[0].read_text())

    def test_dev(self):
        self.init()
        self.guard("git push", None)
        self.guard("git push -f origin main", "ask")
        self.guard("git filter-repo", "ask")
        self.edit()
        self.green()
        self.assertIn("MERGED", self.ship())
        self.assertIn("[skip ci]", self.git("log", "-1", "--format=%B"))
        self.assertEqual(
            self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main")
        )
        self.git("checkout", "-qb", "feat")
        self.edit()
        self.ship(code=64)

    def test_integrate(self):
        self.init()
        self.git("checkout", "-qb", "pkg")
        self.edit()
        self.env["MORSE_PACKAGE"] = "pkg"
        self.green()
        self.call(
            self.bin / "ship.sh",
            "--repo",
            self.repo,
            "--branch",
            "pkg",
            "--stage",
            "dev",
            "--message-file",
            self.message,
            "--files-from",
            self.reviewed,
            "--commit-only",
        )
        del self.env["MORSE_PACKAGE"]
        self.call(self.bin / "integrate.sh", self.repo, "dev", "feat", "pkg")
        self.green()
        self.assertIn("MERGED", self.ship())

    def test_no_ci(self):
        self.init("pet/live")
        self.edit()
        self.green()
        for case in ("none", "empty", "red"):
            self.env["TEST"] = case
            self.assertNotIn("CI GREEN", self.ship("prod", 2))
            self.assertFalse((self.home / "merged").exists())
        self.env["TEST"] = "green"
        self.assertIn("CI GREEN", self.ship("prod"))
        self.assertTrue((self.home / "merged").exists())

    def test_rollback_failure(self):
        self.init("pet/live")
        self.edit()
        self.green()
        out = self.ship(
            "prod",
            7,
            ("--deploy-cmd", "true", "--smoke-cmd", "false", "--rollback-cmd", "false"),
        )
        self.assertIn("ROLLBACK FAILED", out)
        self.assertEqual(self.ctl("status")["packages"]["main"]["last"], "rollback")
        self.ctl("reconcile", "retry-safe", self.git("rev-parse", "HEAD"), code=64)

    def test_unreviewed(self):
        self.init()
        self.edit()
        (self.repo / "extra").write_text("unrelated")
        self.git("add", "extra")
        self.ship(code=3)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "extra")
        self.reviewed.write_text(".\n")
        self.ship(code=3)


if __name__ == "__main__":
    unittest.main()
