"""Worker chain, quota failover and quota message parsing."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_morse

sys.path.insert(0, str(test_morse.SRC))
import quota
import supervise


class Chain(test_morse.Morse):
    """Reuses the fixture. load_tests below drops the inherited cases."""

    def setUp(self):
        super().setUp()
        self.limits = self.home / ".limits"

    def launched(self):
        log = self.home / "launched"
        names = log.read_text().split() if log.exists() else []
        log.unlink(missing_ok=True)
        return names

    def report(self):
        return (self.home / f"out{self.n}").read_text()

    def used(self):
        return self.ctl("status")["used"]

    def content(self):
        return (self.repo / "file a").read_text()

    def block(self, name, seconds):
        self.limits.mkdir(exist_ok=True)
        (self.limits / name).write_text(str(int(time.time()) + seconds))

    def test_work_runs_only_claude(self):
        self.init("work")
        for effort in ("low", "medium", "high"):
            self.worker("ok", effort=effort)
        for role in ("verify", "review", "live", "audit", "ui-audit"):
            self.worker(role=role)
        self.assertEqual(self.launched(), ["claude"] * 8)

    def test_work_refuses_other_workers(self):
        self.init("work")
        for role in ("dev", "verify", "audit"):
            for who in ("codex", "cursor", "fallback"):
                self.worker(who=who, role=role, code=64)
        self.block("codex", 900)
        self.worker(who="codex", code=64)
        for name in ("codex", "cursor"):
            self.env["PRIMARY_WORKER"] = name
            for who in ("auto", "primary", "claude"):
                self.worker(who=who, code=64)
        self.assertEqual((self.launched(), self.used()), ([], 0))

    def test_work_stops_on_quota(self):
        self.init("work")
        self.worker("quota", code=75)
        self.assertEqual(self.launched(), ["claude"])
        self.assertRegex(self.report(), r"skipped claude: no quota until \d{4}-")
        self.assertEqual(self.content(), "initial")

    def test_invalid_profiles(self):
        self.init("work")
        for workers in (["codex"], ["claude", "codex"], ["primary"], "claude"):
            self.rules[0]["workers"] = workers
            self.configure()
            self.ctl("profile", code=64)
        self.rules[0]["workers"] = ["claude"]
        for workers in (["primary", "fallback"], ["codex", "codex"], ["gemini"]):
            self.rules[1]["workers"] = workers
            self.configure()
            self.ctl("profile", code=64)

    def test_pet_order(self):
        self.init()
        for effort, first in (
            ("low", "cursor"),
            ("medium", "codex"),
            ("high", "codex"),
        ):
            self.worker("ok", effort=effort)
            self.assertEqual(self.launched(), [first])
        self.worker("ok", who="primary")
        self.worker("ok", who="claude")
        self.assertEqual(self.launched(), ["codex", "claude"])

    def claude_dirs(self):
        return (self.home / "claude_dirs").read_text().split()

    def test_pet_uses_the_personal_claude_login(self):
        self.init()
        self.worker("ok", who="claude")
        self.assertEqual(self.claude_dirs(), [str(self.home / ".claude-personal")])
        self.worker("quota", code=75, who="claude")
        self.assertTrue((self.limits / "claude-personal").exists())
        self.assertFalse((self.limits / "claude").exists())

    def test_work_uses_the_default_claude_login(self):
        self.init("work")
        self.env["CLAUDE_CONFIG_DIR"] = str(self.home / "elsewhere")
        self.block("claude-personal", 900)
        self.worker("ok")
        self.assertEqual(self.claude_dirs(), ["default"])
        self.assertFalse((self.home / "logins").exists())

    def test_pet_refuses_a_missing_or_company_claude_login(self):
        self.init()
        for status in (
            '{"loggedIn": false}',
            '{"loggedIn": true, "subscriptionType": "team"}',
            '{"loggedIn": true, "subscriptionType": "enterprise"}',
            "not json",
        ):
            (self.home / "claude_status").write_text(status)
            self.worker("ok", who="claude", code=64)
        self.assertEqual((self.launched(), self.used()), ([], 0))

    def models(self, *args, **env):
        scripts = self.home / "skill/scripts"
        if not scripts.exists():
            shutil.copytree(test_morse.SRC, scripts)
        result = subprocess.run(
            ["python3", scripts / "check_models.py", *args],
            env={**self.env, **env}, capture_output=True, text=True, check=False,
        )
        return result.returncode, result.stdout

    def test_model_check_skips_cli_defaults_and_reads_overrides(self):
        code, text = self.models("--workers", "codex,cursor,claude")
        self.assertEqual((code, text), (0, "OK claude CLAUDE_MODEL=CLI default\n"))
        self.assertEqual(self.models("--available", "cursor", "auto")[0], 0)
        code, text = self.models("--workers", "codex", CODEX_MODEL="some-model")
        self.assertEqual(code, 3)
        self.assertIn("STALE-LIST codex", text)
        self.assertEqual(self.models("--workers", "primary")[0], 64)

    def test_low_effort_failover(self):
        self.init()
        self.env.update(TEST_cursor="quota", TEST_codex="quota")
        self.worker("ok", effort="low")
        self.assertEqual(self.launched(), ["cursor", "codex", "claude"])

    def test_custom_keeps_listed_order(self):
        self.rules[2]["workers"] = ["claude", "cursor"]
        self.configure()
        self.init("custom")
        self.worker("ok", effort="low")
        self.worker(who="codex", code=64)
        self.assertEqual(self.launched(), ["claude"])

    def test_dev_failover_restores_and_reports(self):
        self.init()
        self.edit()
        self.env.update(TEST_codex="quota", TEST_cursor="none")
        self.worker()
        self.assertEqual(self.launched(), ["codex", "cursor"])
        self.assertEqual(self.content(), "updated")
        self.assertFalse((self.repo / "junk codex").exists())
        self.assertIn("ran cursor (dev, exit 0)", self.report())
        self.assertIn("skipped codex: no quota until", self.report())
        self.assertEqual(self.used(), 2)

    def test_check_failover_through_check_sh(self):
        self.init()
        self.edit()
        self.env.update(TEST="", TEST_codex="quota", TEST_cursor="quota")
        script = self.bin / "check.sh"
        script.write_text(script.read_text().replace("run-worker.sh", "simulate.sh"))
        out = self.call(script, self.repo, self.brief, self.home / "logs")
        self.assertIn("VERIFIED", out)
        # Two providers are launched once, then skipped by their cached limits.
        self.assertEqual(
            self.launched(), ["codex", "cursor", "claude", "claude", "claude"]
        )
        self.assertEqual(self.used(), 5)
        self.assertEqual(self.content(), "updated")
        context = (self.home / "context").read_text().splitlines()[:3]
        rows = [line.split(" ") for line in context]
        self.assertEqual(len({row[1] for row in rows}), 3, "evidence directories")
        self.assertEqual(len({row[2] for row in rows}), 3, "browser servers")
        self.assertIn("ran claude (verify", (self.home / "logs/verify.md").read_text())

    def test_cursor_runs_every_role(self):
        self.init()
        for role in ("verify", "review", "live", "audit", "ui-audit"):
            self.worker(role=role, who="cursor")
        self.worker("ok", "audit", 65, who="cursor")
        self.assertEqual(self.content(), "initial")
        self.worker("ok", who="cursor")
        for line in (self.home / "arguments").read_text().splitlines():
            is_reader = "ROLE: audit" in line or "ROLE: review" in line
            self.assertEqual("--mode ask" in line, is_reader, line)
            self.assertEqual("--force" in line, not is_reader, line)

    def test_report_about_limits_is_not_quota(self):
        self.init()
        for who in ("claude", "cursor", "codex"):
            for mode, code in (("banner0", 0), ("bare0", 0), ("banner1", 1), ("bare1", 1)):
                self.edit()
                self.worker(mode, code=code, who=who)
                self.assertEqual(self.content(), "updated" if code else "ok\n", mode)
                limit = "claude-personal" if who == "claude" else who
                self.assertFalse((self.limits / limit).exists(), (who, mode))

    def test_quota_text_with_edits_and_exit_0_is_kept(self):
        self.init("work")
        self.worker("polite")
        self.assertEqual(self.content(), "ok\n")
        self.assertFalse((self.limits / "claude").exists())

    def survivors(self):
        found = subprocess.run(
            ["/bin/ps", "-axEwwo", "pid=,command="], capture_output=True, check=True
        ).stdout.decode(errors="replace")
        return [line for line in found.splitlines() if str(self.home) in line]

    def interrupt(self, number, command, whole_group, sigint=signal.SIG_DFL):
        """Signal a launcher whose provider has children that edit the repository."""
        (self.home / "ready").unlink(missing_ok=True)
        self.env["TEST"] = "tree"
        self.launched()
        process = subprocess.Popen(
            [str(part) for part in command],
            env=self.env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            # The test runner itself may be a background job that ignores SIGINT.
            preexec_fn=lambda: signal.signal(signal.SIGINT, sigint),
        )
        deadline = time.time() + 40
        while not (self.repo / "late file").exists() or self.content() != "late":
            self.assertLess(time.time(), deadline, "the provider never started")
            time.sleep(0.1)
        (os.killpg if whole_group else os.kill)(process.pid, number)
        code = process.wait(40)
        self.assertEqual(self.content(), "updated")
        time.sleep(1)
        self.assertEqual(self.content(), "updated")
        self.assertFalse((self.repo / "late file").exists())
        self.assertEqual(self.launched(), ["codex"])
        self.assertEqual(self.survivors(), [])
        self.assertEqual(list(self.home.glob("morse.*")), [])
        self.assertFalse((self.limits / "codex").exists())
        return code

    def test_signals_stop_the_provider_tree(self):
        self.init()
        self.edit()
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            for whole_group in (True, False):
                for who in ("auto", "codex"):
                    self.n += 1
                    report = self.home / f"out{self.n}"
                    code = self.interrupt(
                        number,
                        (self.bin / "simulate.sh", who, "dev", self.repo, self.brief, report),
                        whole_group,
                    )
                    self.assertEqual(code, 128 + number, (number, whole_group, who))
                    self.assertIn("interrupted by a signal", report.read_text())

    def test_group_sigint_when_the_launcher_must_ignore_it(self):
        """Bash cannot trap SIGINT in a job started with "&". The supervisor still stops the tree."""
        self.init()
        self.edit()
        command = (self.bin / "simulate.sh", "auto", "dev", self.repo, self.brief, self.home / "out")
        code = self.interrupt(signal.SIGINT, command, True, sigint=signal.SIG_IGN)
        self.assertEqual(code, 128 + signal.SIGINT)

    def test_signals_stop_check_sh(self):
        self.init()
        self.edit()
        script = self.bin / "check.sh"
        script.write_text(script.read_text().replace("run-worker.sh", "simulate.sh"))
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            command = (script, self.repo, self.brief, self.home / f"logs{number}")
            self.assertEqual(self.interrupt(number, command, False), 128 + number)

    def test_timeout_stops_the_provider_tree(self):
        self.init()
        self.env["FACTORY_WORKER_TIMEOUT"] = "3"
        self.worker("tree", code=124)
        time.sleep(1)
        self.assertEqual(self.content(), "initial")
        self.assertEqual(self.survivors(), [])

    def test_child_surviving_exit_0_is_stopped(self):
        self.init()
        self.worker("linger", code=65)
        time.sleep(1)
        self.assertFalse((self.repo / "other").exists())

    def test_uncertain_tree_keeps_files_and_stops_the_chain(self):
        self.init()
        script = self.bin / "supervise.py"
        script.write_text(script.read_text().replace('"/bin/ps"', '"/usr/bin/false"'))
        self.worker("ok", code=70)
        self.assertEqual(self.launched(), ["codex"])
        self.assertEqual(self.content(), "ok\n")
        self.assertIn("NOT restored", self.report())
        self.assertEqual(len(list(self.home.glob("morse.*"))), 1)
        code = self.interrupt_blind(signal.SIGTERM)
        self.assertEqual(code, 70)
        self.assertEqual(self.launched(), ["codex"])

    def interrupt_blind(self, number):
        self.env["TEST"] = "sleep"
        report = self.home / "blind"
        command = [self.bin / "simulate.sh", "auto", "dev", self.repo, self.brief, report]
        process = subprocess.Popen(command, env=self.env, stderr=subprocess.DEVNULL)
        while not (self.home / "launched").exists():
            time.sleep(0.1)
        process.send_signal(number)
        return process.wait(40)

    def test_ignored_primary_worker_warns(self):
        self.init()
        self.env.update(PRIMARY_WORKER="claude", TEST="ok")
        for who, count in (("auto", 1), ("cursor", 1)):
            result = subprocess.run(
                [self.bin / "simulate.sh", who, "dev", self.repo, self.brief, self.home / who],
                env=self.env, capture_output=True, text=True, check=True,
            )
            self.assertEqual(result.stderr.count("PRIMARY_WORKER=claude is ignored"), count)
        self.assertEqual(self.launched(), ["codex", "cursor"])

    def rewrite_policy(self, **changes):
        path = self.home / ".local/state/morse" / (self.env["MORSE_TASK"] + ".json")
        data = json.loads(path.read_text())
        data["policy"].update(changes)
        path.write_text(json.dumps(data))

    def test_legacy_task_continues_under_current_policy(self):
        for mode, legacy, worker in (
            ("pet", ["primary", "fallback"], "codex"),
            ("work", ["primary"], "claude"),
        ):
            self.env.pop("MORSE_TASK", None)
            if mode == "work":
                self.git("init", "--bare", "-q", self.home / "unused")
                subprocess.run(["rm", "-rf", self.home / "origin"], check=True)
            self.init(mode)
            self.rewrite_policy(workers=legacy)
            self.assertEqual(self.ctl("checks")["passed"], [])
            self.worker("ok")
            self.assertEqual(self.launched(), [worker])
            status = self.ctl("status")
            self.assertEqual(status["policy"], self.ctl("profile"))
            renamed = [e for e in status["log"] if e["phase"] == "workers_renamed"]
            self.assertEqual([e["from"] for e in renamed], [legacy])
            if mode == "work":
                self.worker(who="codex", code=64)

    def test_other_policy_differences_are_refused(self):
        self.init()
        for changes in (
            {"workers": ["claude"]},
            {"workers": ["primary"], "mode": "custom"},
            {"workers": ["primary"], "mode": "pet", "stage": "prod"},
            {"workers": ["primary"], "stage": "dev", "auto_ship": False},
            {"workers": ["primary"], "auto_ship": True, "extra": 1},
        ):
            self.rewrite_policy(**changes)
            self.worker("ok", code=64)
        self.assertEqual(self.launched(), [])

    def test_cached_and_expired_limits(self):
        self.init()
        self.block("codex", 900)
        self.worker("ok")
        self.assertEqual((self.launched(), self.used()), (["cursor"], 1))
        self.assertIn("skipped codex: no quota until", self.report())
        self.block("codex", -5)
        self.worker("ok")
        self.assertEqual(self.launched(), ["codex"])
        self.assertFalse((self.limits / "codex").exists())

    def test_all_exhausted(self):
        self.init()
        self.worker("quota", code=75)
        self.assertEqual(self.launched(), ["codex", "cursor", "claude"])
        for name in ("codex", "cursor", "claude"):
            self.assertIn(f"skipped {name}: no quota until", self.report())
        self.assertEqual(self.content(), "initial")
        used = self.used()
        self.worker("ok", code=75)
        self.assertEqual((self.launched(), self.used()), ([], used))

    def test_no_failover_without_confirmed_quota(self):
        self.init()
        for mode, role, code in (
            ("crash", "dev", 1),
            ("scope", "dev", 65),
            ("fail", "verify", 66),
        ):
            self.worker(mode, role, code)
            self.assertEqual(self.launched(), ["codex"], mode)
            self.assertFalse((self.limits / "codex").exists(), mode)

    def test_failed_restore_stops_the_chain(self):
        self.init()
        self.worker("quota_index", code=70)
        self.assertEqual(self.launched(), ["codex"])

    def test_timeout_never_fails_over(self):
        self.init()
        self.env["FACTORY_WORKER_TIMEOUT"] = "1"
        self.worker("hang", code=124)
        self.assertEqual(self.launched(), ["codex"])
        self.assertFalse((self.limits / "codex").exists())

    def test_existing_report_is_kept(self):
        self.init()
        report = self.home / f"out{self.n + 1}"
        report.write_text("mine")
        self.worker("ok", code=64)
        self.assertEqual((report.read_text(), self.launched()), ("mine", []))

    def test_budget_ends_the_chain(self):
        self.rules[1]["budget"] = {"S": 1}
        self.configure()
        self.init()
        errors = self.stopped("quota")
        self.assertEqual((self.launched(), self.used()), (["codex"], 1))
        self.assertIn("dispatch limit reached", errors)
        self.assertIn("stopped at cursor (dev, exit 64)", self.report())
        self.assertRegex(self.report(), r"skipped codex: no quota until \d{4}-")
        self.assertEqual(self.content(), "initial")

    def stopped(self, mode):
        """Run the chain, expect code 64 and return stderr."""
        self.n += 1
        self.env["TEST"] = mode
        report = self.home / f"out{self.n}"
        result = subprocess.run(
            [self.bin / "simulate.sh", "auto", "dev", self.repo, self.brief, report],
            env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 64, result.stderr)
        return result.stderr

    def test_missing_login_keeps_earlier_reset_times(self):
        self.init()
        (self.home / "claude_status").write_text('{"loggedIn": false}')
        # The first run hits both quotas, the second one reads them from the cache.
        for launched in (["codex", "cursor"], []):
            errors = self.stopped("quota")
            self.assertEqual(self.launched(), launched)
            self.assertIn("no personal claude login", errors)
            self.assertIn("stopped at claude (dev, exit 64)", self.report())
            for name in ("codex", "cursor"):
                self.assertRegex(self.report(), rf"skipped {name}: no quota until \d{{4}}-")
        self.assertEqual(self.content(), "initial")

    def test_refusal_without_exhausted_workers_adds_no_report(self):
        self.rules[1]["workers"] = ["claude", "codex"]
        self.configure()
        self.init()
        (self.home / "claude_status").write_text('{"loggedIn": false}')
        errors = self.stopped("ok")
        self.assertIn("no personal claude login", errors)
        self.assertNotIn("stopped at", errors)
        self.assertFalse((self.home / f"out{self.n}").exists())
        self.assertEqual(self.launched(), [])


class Supervise(unittest.TestCase):
    """Simulated process pictures. No real process is signalled."""

    ROOT, CHILD, OTHER = 5000, 5001, 7000

    def setUp(self):
        self.tree = supervise.Tree(self.ROOT, "MORSE_RUN=token")
        self.killed = []
        self.table = {
            os.getpid(): self.row(1, os.getpgrp()),
            self.ROOT: self.row(os.getpid(), self.ROOT),
            self.CHILD: self.row(self.ROOT, self.CHILD, "start 1"),
        }
        self.patch("processes", lambda detached: self.table)
        self.patch("start_of", lambda pid: self.table[pid].start)
        self.patch("GRACE_SECONDS", 0.2)
        self.patch("KILL_SECONDS", 0.2)
        self.patch("POLL_SECONDS", 0.01)
        killer = mock.patch.object(supervise.os, "kill", self.kill)
        killer.start()
        self.addCleanup(killer.stop)

    def patch(self, name, value):
        patcher = mock.patch.object(supervise, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def row(self, parent, group, start="start 0", zombie=False, command="x"):
        return supervise.Process(parent, group, zombie, start, command)

    def kill(self, pid, number):
        self.killed.append(pid)
        self.table[pid] = self.table[pid]._replace(is_zombie=True)

    def test_reused_pid_does_not_adopt_unrelated_children(self):
        self.assertEqual(set(self.tree.scan()), {self.ROOT, self.CHILD})
        # The child died. Its pid now leads an unrelated process group.
        self.table[self.CHILD] = self.row(1, self.CHILD, "start 9")
        self.table[self.OTHER] = self.row(self.CHILD, self.CHILD, "start 9")
        self.assertEqual(self.tree.scan(), [self.ROOT])
        self.assertTrue(self.tree.stop())
        self.assertEqual(self.killed, [self.ROOT])

    def test_pid_reused_between_scan_and_kill_is_spared(self):
        self.tree.scan()
        self.patch("start_of", lambda pid: "start 9")
        self.tree.send(self.CHILD, 15)
        self.patch("start_of", lambda pid: None)
        self.tree.send(self.CHILD, 15)
        self.assertEqual(self.killed, [])

    def test_group_and_marker_find_orphans(self):
        self.tree.scan()
        self.table[self.OTHER] = self.row(1, self.CHILD)
        self.table[7001] = self.row(1, 7001, command="x MORSE_RUN=token")
        self.table[7002] = self.row(1, os.getpgrp())
        self.assertTrue(self.tree.stop())
        self.assertEqual(set(self.killed), {self.ROOT, self.CHILD, self.OTHER, 7001})

    def test_permission_error_is_uncertain(self):
        def refuse(pid, number):
            if pid == self.CHILD:
                raise PermissionError
            self.kill(pid, number)

        with mock.patch.object(supervise.os, "kill", refuse):
            self.assertFalse(self.tree.stop())
        self.assertEqual(self.killed, [self.ROOT])

    def test_blind_stop_signals_only_the_owned_child(self):
        self.tree.scan()
        self.patch("processes", lambda detached: None)
        self.assertFalse(self.tree.stop())
        self.assertEqual(set(self.killed), {self.ROOT})


class ProcessList(unittest.TestCase):
    def test_ps_failing_once_is_retried(self):
        real, calls = subprocess.run, []

        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("fork failed")
            return real(*args, **kwargs)

        with mock.patch.object(supervise.subprocess, "run", flaky):
            table = supervise.processes(True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(table[os.getpid()].start, supervise.start_of(os.getpid()))

    def test_ps_failing_always_gives_no_picture(self):
        failed = mock.Mock(side_effect=OSError)
        with mock.patch.object(supervise.subprocess, "run", failed):
            self.assertIsNone(supervise.processes(False))
        self.assertEqual(failed.call_count, supervise.PS_ATTEMPTS)


class Quota(unittest.TestCase):
    KYIV = ZoneInfo("Europe/Kiev")
    NOW = int(datetime(2026, 12, 28, 17, 0, tzinfo=KYIV).timestamp())

    def until(self, worker, text, status=1):
        streams = ("", text) if worker == "codex" else (text, "")
        return quota.blocked_until(worker, status, *streams, self.NOW)

    def kyiv(self, *parts):
        return int(datetime(*parts, tzinfo=self.KYIV).timestamp())

    def local(self, *parts):
        return int(datetime(*parts).timestamp())

    def test_claude(self):
        for text, want in (
            ("weekly limit · resets Jan 2 at 4pm (Europe/Kiev)", (2027, 1, 2, 16)),
            ("session limit · resets 7:30pm (Europe/Kiev)", (2026, 12, 28, 19, 30)),
            ("weekly limit · resets 4pm (Europe/Kiev)", (2026, 12, 29, 16)),
            (
                "Fable limit · resets Dec 30 at 4pm (Europe/Kiev). Switch to another model to continue.",
                (2026, 12, 30, 16),
            ),
        ):
            self.assertEqual(
                self.until("claude", "You've hit your " + text), self.kyiv(*want), text
            )
        spend = "You've hit your individual spend limit · run /usage-credits to ask"
        for text in (
            spend,
            "You've hit your session limit",
            "The organization you're using is out of usage credits for Claude Code"
            " · Whoever manages its billing can add credits",
        ):
            for status in (0, 1):
                self.assertEqual(self.until("claude", text, status), self.NOW + 3600)
        plain = (
            "You have reached your specified API usage limits."
            " You will regain access on 2027-01-01 at 00:00 UTC."
        )
        wrapped = (
            'API Error: 400 {"type":"error","error":{"type":"invalid_request_error",'
            f'"message":"{plain}"}},"request_id":"req_1"}}'
        )
        want = int(datetime(2027, 1, 1, tzinfo=ZoneInfo("UTC")).timestamp())
        for text in (plain, "API Error: 400 " + plain, wrapped):
            self.assertEqual(self.until("claude", text), want, text)

    def test_codex(self):
        text = "ERROR: You’ve hit your usage limit. Visit https://x or try again at "
        self.assertEqual(
            self.until("codex", text + "Jan 3rd, 2027 12:11 AM."),
            self.local(2027, 1, 3, 0, 11),
        )
        ending = "\ntokens used\n12 345\nsession id: 01-ab\n"
        self.assertGreater(self.until("codex", text + "5:38 PM." + ending), self.NOW)
        self.assertIsNone(self.until("codex", text + "5:38 PM.\nexited 0 in 5ms"))
        report = quota.blocked_until("codex", 1, "report", text + "5:38 PM.", self.NOW)
        self.assertIsNone(report)

    def test_cursor(self):
        text = (
            "Error: You've hit your usage limit You've saved $464 on API model usage this month"
            " with Pro. Switch to a different model or set a Spend Limit to continue with Auto."
            " Your usage limits will reset when your monthly cycle ends on 1/9/2027."
        )
        self.assertEqual(self.until("cursor", text), self.local(2027, 1, 9))
        self.assertIsNone(self.until("cursor", text, 0))
        self.assertIsNone(self.until("cursor", "You've hit your usage limit"))
        self.assertIsNone(self.until("cursor", "VERDICT: PASS\n" + text))
        capped = self.until("cursor", text.replace("2027", "2029"))
        self.assertEqual(capped, self.NOW + 31 * 86400)

    def test_ordinary_text_is_not_quota(self):
        for text in (
            "API rate limit exceeded",
            "  throw new Error('usage limit reached')",
            'The banner says "You\'ve hit your usage limit" in red',
            "ERROR: exceeded retry limit, last status: 429 Too Many Requests",
            "EVIDENCE: usage limit reached banner renders",
            "Usage limit reached banner now renders.",
            "Usage limit reached handling: test fails",
            "You've hit your weekly limit now shows in the banner",
            "You've hit your weekly limit · resets label is translated",
            "ERROR: usage limit reached",
        ):
            for worker in ("codex", "cursor", "claude"):
                for status in (0, 1):
                    self.assertIsNone(self.until(worker, text, status), (worker, text))
        # Codex logs the output of the commands it runs.
        self.assertIsNone(self.until("codex", "You've hit your usage limit"))
        long_report = "You've hit your weekly limit\nis the new copy\na\nb"
        self.assertIsNone(self.until("claude", long_report, 0))


def load_tests(loader, tests, pattern):
    names = [n for n in vars(Chain) if n.startswith("test_")]
    suite = unittest.TestSuite(Chain(n) for n in names)
    for case in (Quota, Supervise, ProcessList):
        suite.addTests(loader.loadTestsFromTestCase(case))
    return suite


if __name__ == "__main__":
    unittest.main()
