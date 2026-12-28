"""Report format, resumed check sequences and the guard's word matching."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_morse

sys.path.insert(0, str(test_morse.SRC))
import report

PASS = "VERDICT: PASS\nEVIDENCE: `make test` exit 0, 12 passed\n"
DIMENSIONS = "".join(label + ": PASS\n" for label in report.DIMENSIONS)
COMPARISON = "COMPARISON: header and spacing match, only the title differs\n"
DESIGN = PASS + DIMENSIONS + COMPARISON


class ReportText(unittest.TestCase):
    def accept(self, text):
        report.require_pass(text)
        report.require_evidence(text)

    def reject(self, text, kind):
        with self.assertRaises(ValueError, msg=text) as caught:
            self.accept(text)
        self.assertIs(type(caught.exception), kind, (text, caught.exception))

    def test_accepts_harmless_variants(self):
        for text in (
            PASS,
            "All checks passed.\n\nVERDICT: PASS\n\nEVIDENCE:\n\n**Stack.** Built it, 13/13 smoke checks.\n",
            "VERDICT: PASS\n\nEVIDENCE:\n- **Scope.** 11 modified files.\n- Tests: 37 pass, 0 fail.\n",
            "VERDICT: PASS\nEVIDENCE:\nCommands:\n- make test, exit 0\n",
            PASS + "UI: YES\n\nThe stopped command had finished.\n\n"
            "VERDICT: PASS\nEVIDENCE: as in my previous message.\nUI: YES\n",
            "**VERDICT: PASS**\n**EVIDENCE:** make test exit 0\n",
            "## VERDICT: PASS.\n## EVIDENCE:\nmake test exit 0\n",
            "VERDICT:\nPASS\nEVIDENCE: make test exit 0\n",
            "VERDICT: PASS\nEVIDENCE: see below\n- make test: 40 passed\n",
            "VERDICT: PASS\nEVIDENCE: <https://ci.example.org/run/1>\n",
            "VERDICT: PASS\nEVIDENCE: see below\n- npm test: 40 passed, 0 skipped\n",
            "VERDICT: PASS\nEVIDENCE:\n- npm test: 40 passed, 0 skipped\n",
            "VERDICT: PASS\nEVIDENCE: see below\n- npm test passed\n",
            "VERDICT: PASS\nEVIDENCE: see below\n- make test: exit 0, nothing failed\n",
            "**VERDICT: PASS**\nEVIDENCE: test result: ok. 12 passed; 0 failed\n",
            PASS.replace("\n", "\r\n"),
            PASS + "So the verdict stands.\n" + PASS,
            PASS + "The earlier run ended with VERDICT: FAIL and was fixed.\n",
        ):
            self.accept(text)

    def test_failures_stay_failures(self):
        for text in (
            "VERDICT: FAIL\nEVIDENCE: 2 tests fail\n",
            "VERDICT: FAIL - 2 tests\nEVIDENCE: 2 tests fail\n",
            PASS + "VERDICT: FAIL\n",
            "VERDICT: FAIL\n" + PASS,
            PASS + "**VERDICT: FAIL**\n",
            PASS + "> VERDICT: FAIL\n",
            PASS + "- verdict: fail\n",
            PASS + "VERDICT:\n\nFAIL\n",
            "Result: **FAIL**\nEVIDENCE: 2 tests fail\n",
            "The verdict is FAIL.\nEVIDENCE: 2 tests fail\n",
            "VERDICT (final): FAIL\nEVIDENCE: 2 tests fail\n",
            PASS + PASS + "Updated VERDICT: FAIL\n",
            PASS + PASS + "1. VERDICT: FAIL\n",
            PASS + PASS + "Final verdict after the second full run: FAIL\n",
            PASS + PASS + "RESULT (final): FAIL\n",
            PASS + PASS + "Overall: FAIL\n",
            PASS + PASS + "Status: BLOCKED\n",
            PASS + PASS + "Final verdict: UNVERIFIED\n",
            PASS + PASS + "Final verdict: changes requested\n",
            PASS + PASS + "Final verdict: CANNOT PASS\n",
            "VERDICT: PASS\fFAIL\nEVIDENCE: make test\n",
            PASS + PASS + "Updated VERDICT: BLOCKED\n",
            PASS + PASS + "Updated VERDICT: NOT PASS\n",
            PASS + PASS + "| VERDICT: FAIL |\n",
            "**VERDICT: PASS**\nEVIDENCE: make test\nFinal VERDICT: FAIL\n",
            "**VERDICT: PASS**\nEVIDENCE: make test\nRESULT: FAIL\n",
            "**VERDICT: PASS**\nEVIDENCE: make test\nVERDICT (final): FAIL\n",
            "VERDICT: PASS|FAIL\nEVIDENCE: make test exit 0\n",
            "VERDICT: BLOCKED\nEVIDENCE: no database\n",
            PASS + "VERDICT: PARTIAL\n",
            PASS + "[HIGH] token is logged\n",
            PASS + "[critical] data loss\n",
            PASS + "- [BLOCKER] no rollback\n",
        ):
            self.reject(text, ValueError)

    def test_unclear_reports_are_not_accepted(self):
        for text in (
            "",
            "Everything is fine.\nEVIDENCE: make test exit 0\n",
            "VERDICT: PASS with one open question\nEVIDENCE: make test exit 0\n",
            "> VERDICT: PASS\nEVIDENCE: make test exit 0\n",
            "VERDICT: PASS\n",
            "VERDICT: PASS\nEVIDENCE:\n",
            "EVIDENCE:\nVERDICT: PASS\nUI: YES\n",
            "VERDICT: PASS\nEVIDENCE:\n\nFindings: none\n",
            "VERDICT: PASS\nEVIDENCE: none\n",
            "VERDICT: PASS\nEVIDENCE:\nNot run.\n",
            "VERDICT: PASS\nEVIDENCE:\nNo tests were run.\n",
            "VERDICT: PASS\nEVIDENCE:\n- Browser QA skipped: port 3000 was busy.\n",
            "VERDICT: PASS\nEVIDENCE:\n- `npm test` failed: 2 of 40 tests fail.\n",
            "VERDICT: PASS\nEVIDENCE:\n- Tests not executed: npm ci exited 1.\n",
            "VERDICT: PASS\nEVIDENCE:\n- Browser QA was skipped, port 3000 was busy.\n",
            "VERDICT: PASS\nEVIDENCE:\nTests were never executed.\n",
            "VERDICT: PASS\nEVIDENCE:\nI haven't run the 40 tests.\n",
            "VERDICT: PASS\nEVIDENCE:\nLet me know if you need anything.\n",
            "VERDICT: PASS\nEVIDENCE:\nI could not start the server.\n",
            "VERDICT: PASS\nEVIDENCE:\n## Coverage gaps\nTests are missing.\n",
            "    VERDICT: PASS\nEVIDENCE: make test exit 0\n",
            "VERDICT: PASS\nEVIDENCE:\nN/A\n",
            "VERDICT: PASS\nEVIDENCE: <specific commands, build and actual results>\n",
            "VERDICT: PASS\nThe evidence: make test exit 0\n",
        ):
            self.reject(text, report.Unreadable)

    def test_new_screen(self):
        for text in (
            "BASELINE: NEW",
            "BASELINE: NEW\nThe page did not exist.",
            "BASELINE: NEW. The page did not exist at the base.",
            "**BASELINE: NEW**",
            "BASELINE: NEW. No earlier version existed.",
        ):
            self.assertTrue(report.is_new_screen(text), text)
        for text in (
            "",
            "BASELINE: N/A",
            "BASELINE: NEWER build",
            "BASELINE: NEW: NO",
            "BASELINE: NEW (not applicable, the screen already existed)",
            "BASELINE: NEW - before screenshots could not be captured",
            "BASELINE: NEW. Before screenshots of the existing screen are missing.",
            "BASELINE: NEW. The page did not exist on mobile, desktop already existed.",
            "BASELINE: NEW. Looks good.",
            "BASELINE: NEW. No earlier version, the base server failed to start.",
            "BASELINE: NEW. The page did not exist on the base server.",
            "BASELINE: NEW. No earlier version could be started.",
            "BASELINE: NEW. No previous version was running.",
            "BASELINE: NEW. No earlier screenshots were captured.",
            "BASELINE: NEW. No previous build was available for before images.",
            "BASELINE: NEW. The base build did not exist locally.",
            "BASELINE: NEW. The page was skipped, the base build did not exist.",
            "BASELINE: NEW screens and one existing",
            "BASELINE: not NEW",
            "BASELINE: NEW\nBASELINE: existing",
            "COMPARISON: BASELINE: N/A. Nothing is rendered.",
            "COMPARISON: BASELINE: NEW",
        ):
            self.assertFalse(report.is_new_screen(text), text)

    def test_design_text(self):
        reason = "`left-borders` at about.html:120 marks a required field"
        for text in (
            f"EXCEPTIONS: {reason}\n",
            f"EXCEPTIONS:\n- {reason}\n",
            f"EXCEPTIONS:\n\n1. {reason}\n",
        ):
            report.require_design_text(DESIGN + text, True)
        report.require_design_text(DESIGN + DIMENSIONS, False)
        report.require_design_text(
            PASS + DIMENSIONS + "COMPARISON:\n- At 1440 the header matches.\n", False
        )
        report.require_design_text(
            PASS + DIMENSIONS + "COMPARISON:\nDesktop: 1440 px header unchanged.\n", False
        )
        for text, is_flagged in (
            (DESIGN, True),
            (DESIGN + "EXCEPTIONS:\nThe scan hits were not reviewed.\n", True),
            (DESIGN + "EXCEPTIONS:\nHits in Page.tsx were never looked at.\n", True),
            (PASS + DIMENSIONS + "COMPARISON:\nNo comparison was made at 1440.\n", False),
            (DESIGN + "EXCEPTIONS:\nAll of the hits are fine by me\n", True),
            (PASS + DIMENSIONS + "COMPARISON:\nI could not compare it.\n", False),
            (DESIGN + "EXCEPTIONS:\n", True),
            (DESIGN + "EXCEPTIONS: none\n", True),
            (DESIGN + "EXCEPTIONS:\n\nFindings: the label wraps on mobile\n", True),
            (DESIGN + "EXCEPTIONS:\n\n## Other\nthe label wraps on mobile\n", True),
            (DESIGN + "EXCEPTIONS:\nVISUAL: PASS\nlong enough text here\n", True),
            (PASS + DIMENSIONS, False),
            (PASS + DIMENSIONS + "COMPARISON:\n\nFindings: label wraps\n", False),
            (PASS + COMPARISON, False),
            (DESIGN.replace("SLOP: PASS", "SLOP: PASS except the hero"), False),
        ):
            with self.assertRaises(report.Unreadable, msg=text):
                report.require_design_text(text, is_flagged)

    def test_failed_dimension(self):
        for line in (
            "SLOP: FAIL",
            "**SLOP: FAIL**",
            "SLOP: FAIL - hero",
            "- SLOP: FAIL",
            "> SLOP: FAIL",
            "Updated SLOP: FAIL",
            "• SLOP: FAIL",
            "1) SLOP: FAIL",
            "SLOP - FAIL",
            "| SLOP | FAIL |",
            "| Slop | FAIL |",
            "- Slop: FAIL",
            "- SLOP: FAILED",
            "- SLOP: NOT CHECKED",
            "SLOP:\n\nFAIL",
        ):
            with self.assertRaises(ValueError) as caught:
                report.require_no_failed_dimension(DESIGN + line)
            self.assertIs(type(caught.exception), ValueError)
        for line in ("- Slop (mobile): FAIL", "Slop result: FAIL"):
            with self.assertRaises(ValueError):
                report.require_no_failed_dimension(DESIGN + DIMENSIONS + line)
        report.require_no_failed_dimension(
            DESIGN + "- Interaction: failed login shows an inline error\n"
            "Accessibility: failing contrast from round 1 is fixed\n"
        )


class Checks(test_morse.Morse):
    """Reuses the fixture. load_tests below drops the inherited cases."""

    def init(self, mode="pet"):
        super().init(mode)
        self.edit()
        self.script = self.bin / "check.sh"
        self.script.write_text(
            self.script.read_text().replace("run-worker.sh", "simulate.sh")
        )
        self.env["TEST"] = "script"
        self.runs = 0

    def write(self, role, text):
        (self.home / f"report_{role}").write_text(text)

    def sequence(self, *options, code=0):
        """Run check.sh and return the stages it started and kept."""
        self.runs += 1
        self.logs = self.home / f"logs{self.runs}"
        out = self.call(
            self.script, self.repo, self.brief, self.logs, *options, code=code
        )
        lines = [line.split() for line in out.splitlines()]
        return (
            [line[1] for line in lines if line[0] == "CHECK"],
            [line[1] for line in lines if line[0] == "KEPT"],
        )

    def missing(self):
        return self.ctl("checks")["missing"]

    def test_format_rejection_resumes_on_the_same_tree(self):
        self.init()
        self.write("live", "VERDICT: PASS\n")
        self.assertEqual(self.sequence(code=67)[0], ["verify", "review", "live"])
        rejected = (self.logs / "live.md").read_text()
        self.assertTrue(rejected.startswith("REPORT REJECTED"), rejected)
        self.assertIn("EVIDENCE", rejected)
        self.assertIn("VERDICT: PASS", rejected)
        self.assertEqual(self.missing(), ["live"])
        self.write("live", PASS)
        self.assertEqual(self.sequence(), (["live"], ["verify", "review"]))
        self.assertEqual(self.missing(), [])

    def test_failure_is_reported_as_a_failure(self):
        self.init()
        self.write("review", "VERDICT: FAIL\nEVIDENCE: the lock is skipped\n")
        self.assertEqual(self.sequence(code=66)[0], ["verify", "review"])
        self.assertTrue(
            (self.logs / "review.md").read_text().startswith("CHECK FAILED")
        )
        self.assertEqual(self.missing(), ["review", "live"])

    def test_changed_tree_branch_or_base_starts_over(self):
        self.init()
        every_stage = (["verify", "review", "live"], [])
        self.assertEqual(self.sequence(), every_stage)
        (self.repo / "file a").write_text("changed")
        self.assertEqual(self.sequence(), every_stage)
        (self.repo / "new file").write_text("untracked")
        self.assertEqual(self.sequence(), every_stage)
        self.git("checkout", "-qb", "other")
        self.assertEqual(self.sequence(), every_stage)
        self.ctl("refresh", "origin/main")
        self.assertEqual(self.sequence(), every_stage)
        self.assertEqual(self.sequence(), ([], ["verify", "review", "live"]))

    def test_fresh_starts_over(self):
        self.init()
        self.sequence()
        self.assertEqual(
            self.sequence("high", "--fresh"), (["verify", "review", "live"], [])
        )
        self.write("verify", "VERDICT: FAIL\n")
        self.sequence("--fresh", code=66)
        self.assertEqual(self.missing(), ["verify", "review", "live"])
        self.sequence("later", code=64)

    def test_design_report(self):
        self.init()
        page = self.repo / "Page.tsx"
        page.write_text('<a class="blur-3xl">Learn more →</a>')
        self.write("design", DESIGN)
        # Correct text without the screenshots is missing evidence, not a format slip.
        self.assertEqual(
            self.sequence(code=66)[0], ["verify", "review", "design"]
        )
        self.screenshots(["after"])
        self.write("design", DESIGN.replace("only the", "BASELINE: N/A, only the"))
        self.assertEqual(self.sequence(code=66), (["design"], ["verify", "review"]))
        self.write("design", DESIGN + "BASELINE: NEW. The page did not exist.\nSLOP: FAIL\n")
        self.sequence(code=66)
        text = DESIGN + "BASELINE: NEW. The page did not exist.\n"
        self.write("design", text.replace("COMPARISON", "Compared"))
        self.sequence(code=67)
        self.write("design", text + "EXCEPTIONS:\n- `arrows` at Page.tsx:1 is a link\n")
        self.assertEqual(
            self.sequence(), (["design", "live"], ["verify", "review"])
        )

    def test_every_check_role_gets_the_format(self):
        self.init()
        for role in ("verify", "review", "design", "live"):
            info = self.home / "info.json"
            info.write_text('{"stamp": {"base": "main"}, "ui": []}')
            folder = self.home / f"evidence-{role}"
            folder.mkdir()
            brief = self.call(
                "python3", "-I", self.bin / "visual.py", role, self.repo, info, folder
            )
            self.assertEqual(brief.count("REPORT FORMAT."), 1, role)

    def test_guard_ignores_harmless_commands(self):
        self.init("work")
        for command in (
            "git merge-base main HEAD",
            "git merge-tree main feat",
            "echo $(git merge-base main HEAD)",
            "bash -c 'git merge-tree main feat'",
            "grep -rn TZ docker-compose.yml deploy .github",
            "ls ./deploy && cat deploy/readme",
            "if [ -d deploy ]; then ls deploy; fi",
            "LC_ALL=C grep x deploy",
            "git diff main -- deploy",
            "grep -rn TZ deploy 2>&1 | head -5",
            "cd deploy && git -C .. log -3 deploy",
        ):
            self.guard(command, None)

    def test_guard_still_asks(self):
        self.init("work")
        for command in (
            "git merge feat",
            "git push",
            "git commit -m x",
            "git reset --hard",
            "git commit-tree HEAD^{tree}",
            "bash -c 'git merge x'",
            "bash -c 'git push'",
            "bash -c 'git commit-tree x'",
            "bash -c 'git merge-base a b; git merge x'",
            "git push origin deploy",
            "deploy prod",
            "./scripts/deploy prod",
            "env A=1 deploy prod",
            "A=1 deploy prod",
            "sudo -u app deploy prod",
            "nohup deploy prod",
            "npm run deploy",
            "grep x f; deploy prod",
            "grep x f && deploy prod",
            "grep x f | deploy prod",
            "grep x f\ndeploy prod",
            "grep x $(deploy prod)",
            "if true; then deploy prod; fi",
            "{ deploy prod; }",
            "find . -name x -exec deploy prod",
            "cat deploy | bash",
            "ls | xargs deploy",
            "git bisect run deploy",
            "cat ` deploy prod `",
            "git deploy prod",
            "cp deploy /tmp/x && /tmp/x prod",
            "ln -s deploy d; ./d",
            "cat deploy | $SHELL",
            "cat deploy | python3.12",
            "cat deploy | kubectl apply -f -",
            "echo deploy | sh",
            "git difftool -x deploy",
            "git grep -O deploy x",
            "git fetch --upload-pack deploy o",
            "sort --compress-program deploy f",
            "rg --pre deploy x",
            "rg --hostname-bin deploy x",
            "git grep --op deploy x",
            "gh pr create",
            "gh pr merge 2",
        ):
            self.guard(command, "ask")


def load_tests(loader, tests, pattern):
    names = [name for name in vars(Checks) if name.startswith("test_")]
    suite = unittest.TestSuite(Checks(name) for name in names)
    suite.addTests(loader.loadTestsFromTestCase(ReportText))
    return suite


if __name__ == "__main__":
    unittest.main()
