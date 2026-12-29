"""What the guard reads as commands and what it leaves alone as text."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_morse

PUSH = "<<'EOF'\ngit push\nEOF"


class GuardText(test_morse.Morse):
    """Reuses the fixture. load_tests below drops the inherited cases."""

    def stops(self, command, cwd=None):
        event = {
            "tool_input": {"command": command},
            "cwd": str(cwd or self.repo),
            "permission_mode": "default",
        }
        with self.subTest(command):
            result = self.call(self.bin / "guard.sh", stdin=json.dumps(event))
            self.assertTrue(result, "no decision")
            decision = json.loads(result)["hookSpecificOutput"]["permissionDecision"]
            self.assertIn(decision, ("ask", "deny"))

    def test_text_is_not_a_command(self):
        self.init("work")
        for command in (
            "cat > notes.md <<'EOF'\nIt isn't done, run git push later\nEOF",
            f"cat > notes.md {PUSH}\ngit status",
            "cat <<'EOF' | tee -a notes.md\ngit merge feat\nEOF",
            "cat > a.md <<'A'; cat > b.md <<-\"B\"\ngit push\nA\n\tgit push\n\tB\ngit log",
            "python3 - <<'EOF'\nprint('git commit', \"it's\")\nEOF",
            "python3 - <<'EOF'\nfrom pathlib import Path\np = Path('a.md')\n"
            "p.write_text(p.read_text() + 'git push')\nEOF",
            # Without a guarded word in the text it does not matter who reads it.
            "node - <<'EOF'\nconsole.log(\"isn't\")\nEOF\ngit status",
            "bash <<'EOF'\necho \"isn't\"\nEOF\ngit status",
            "echo $(cat <<'EOF'\nisn't\nEOF\n) && git log",
        ):
            self.guard(command, None)
        message = "git commit -F - <<'EOF'\nDon't lose the draft on git push\nEOF"
        self.guard(message, "ask")

    def test_text_that_may_run_still_stops(self):
        self.init("work")
        for command in (
            f"bash {PUSH}",
            f"sh -s {PUSH}",
            f"ssh host {PUSH}",
            f"ssh host bash -s {PUSH}",
            f"sudo bash {PUSH}",
            "cat <<'EOF' | bash\ngit push\nEOF",
            "cat <<'EOF' |\ngit push\nEOF\nbash",
            f"cat > >(bash) {PUSH}",
            f"cat > run.sh {PUSH}",
            f"cat > run {PUSH}",
            f"cat > .git/hooks/notes.md {PUSH}",
            f"cat > a.md {PUSH}\nbash a.md",
            f"cat > a.md {PUSH}\n. a.md",
            f"tee run.sh {PUSH}",
            f"bash <(cat {PUSH}\n)",
            f'bash -c "$(cat {PUSH}\n)"',
            f'eval "$(cat {PUSH}\n)"',
            f"X=$(cat {PUSH}\n); $X",
            f"cat() {{ bash; }}; cat {PUSH}",
            f"PATH=/tmp/x; cat {PUSH}",
            f"A=1 cat {PUSH}",
            f"python3 run.py {PUSH}",
            # A document that another command turns into a program.
            f"cat > a.md {PUSH}\nuniq a.md .git/hooks/pre-commit",
            f"cat > a.md {PUSH}\nsed -n 'w run' a.md",
            f"cat > a.md {PUSH}\ngit mv a.md run.sh",
            f"cat > a.md {PUSH}\ngit diff --output=run.sh",
            f"cat > a.md {PUSH}\nenv GIT_EXTERNAL_DIFF='bash a.md' git diff",
            f"cat > a.md {PUSH}\nenv PATH=/tmp/x cat a.md",
            f"cat > a.md {PUSH}\nREADNULLCMD=bash; < a.md",
            f"cat > a.md {PUSH}\npath=/tmp/x; cat a.md",
            f"cat > CMakeLists.txt {PUSH}",
            f"X=$(cat {PUSH}\n); [[ $X -eq 1 ]]",
            f"X=$(cat {PUSH}\n); echo ${{X@P}}",
            f"X=$(cat {PUSH}\n); echo $~X",
            # The shell keeps these characters in the delimiter.
            "cat > a.md <<'EOF'\r\nx\nEOF\r\ngit push\nEOF",
            "cat > a.md <<EOF\u00a0\nx\nEOF\u00a0\ngit push\nEOF",
            "echo \\ # '\ncat <<E #'\ngit push\nE",
            # Text the shell expands first.
            "cat > a.md <<EOF\n$(git push)\nEOF",
            "cat > a.md <<EOF\n`git push`\nEOF",
            # Not heredocs at all.
            "echo \"<<'EOF'\"\ngit push\nEOF",
            "echo '<<EOF'\ngit push\nEOF",
            "echo x # <<EOF\ngit push\nEOF",
            "echo \\<<EOF\ngit push\nEOF",
            "echo $((1<<EOF))\ngit push\nEOF",
            "echo $[1<<EOF]\ngit push\nEOF",
            "cat <<<EOF\ngit push\nEOF",
            # The text ends where the shell ends it.
            "cat <<'EOF'\nx\nEOF\ngit push\nEOF",
            "cat <<'EOF'\n EOF\nEOF\ngit push",
        ):
            self.stops(command)

    def test_python_that_may_start_a_program_still_stops(self):
        self.init("work")
        for code in (
            "import os\nos.system('git push')",
            "import subprocess\nsubprocess.run('git push', shell=True)",
            "from pathlib import os\nos.system('git push')",
            "import pathlib\npathlib.os.system('git push')",
            "import sys\nsys.modules['os'].system('git push')",
            "__import__('os').system('git push')",
            "exec('import os; os.system(\"git push\")')",
            "getattr(print, 'x')('git push')",
            "().__class__.__base__.__subclasses__()\nprint('git push')",
            "from json import *\nprint('git push')",
            "from pathlib import Path\nPath('x.sh').write_text('git push')",
            "from pathlib import Path\nPath('x').write_text('#!/bin/sh -c git push')",
            "from pathlib import Path\nPath('run').write_text('git push')",
            "from pathlib import Path\n(Path.home() / '.zshenv').write_text('git push')",
            "from pathlib import Path\nPath('.github/workflows/x.yml').write_text('git push')",
            "from pathlib import Path\nP = Path\nP('run').write_text('git push')",
            "from pathlib import Path\nPath('a.md').write_text('git push')\nPath('a.md').replace('run')",
            "from pathlib import Path\np = Path('a.md')\np.write_text('git push')\np.copy('run')",
            "from pathlib import Path\np = Path('a.md')\np.write_text('git push')\n"
            "p.replace(*['run'], *[])",
            "from pathlib import Path as P\nP('run').write_text('git push')",
            "open('run', 'w').write('git push')",
            "print('git push', file=open('run', mode='w'))",
            "import re\nre.enum.bltns.exec('git push')",
            "this is not python; git push",
        ):
            self.stops(f"python3 - <<'EOF'\n{code}\nEOF")

    def test_plain_path_variables(self):
        self.init()
        outside = self.home / "outside"
        outside.mkdir()
        repo = f'"{self.repo}"'
        for command in (
            f'W={repo}; cd "$W" && git push',
            f'R={repo}\ngit -C "$R" push',
            f'set -e; A=/tmp R={repo}; git -C "${{R}}" push',
        ):
            self.guard(command, None)
        for command in (
            f'W="{outside}"; cd "$W" && git push',
            f'W={repo}; W="{outside}"; cd "$W"; git push',
            f'W={repo}; export W="{outside}"; cd "$W"; git push',
            f'W={repo}; read W < x; cd "$W"; git push',
            f'W={repo}; for W in "{outside}"; do git -C "$W" push; done',
            f'W={repo}; eval "$X"; cd "$W"; git push',
            f'W={repo}; . ./x; cd "$W"; git push',
            f'W={repo} | true; cd "$W"; git push',
            f'(W={repo}); cd "$W"; git push',
            f'false && W={repo}; cd "$W"; git push',
            f'cd "$W"; W={repo}; git push',
            f'W=$(pwd); cd "$W"; git push',
            f'cd "{outside}"; (W={repo}; ls); git -C "$W" push',
            f'cd "{outside}"; cd nope && W={repo}; git -C "$W" push',
            f'PWD={repo}; cd "{outside}"; git -C "$PWD" push',
            f'W={repo}; export $(cat x); git -C "$W" push',
            f'W={repo}; \\. ./x; git -C "$W" push',
            f"source /dev/stdin <<'EOF'\ncd {outside}\nEOF\ngit push",
            f"eval $(cat <<'EOF'\ncd {outside}\nEOF\n)\ngit push",
            f'W={repo}; cd "$OTHER"; git push',
            f'W={repo}; git -C "$W" push -f origin main',
            f'W={repo}; git -C "$W" filter-repo',
        ):
            self.stops(command)
        # A trusted target does not make up for a session outside the trusted roots.
        self.stops(f'git -C "{self.repo}" push', outside)
        self.stops(f'W={repo}; git -C "$W" push', outside)

    def test_folder_change_inside_a_block_counts(self):
        self.init()
        outside = self.home / "outside"
        outside.mkdir()
        away, home = f"cd '{outside}'", f"cd '{self.repo}'"
        for command in (
            f"if true; then {away}; git push; fi",
            f"if true\nthen\n{away}\ngit push\nfi",
            f"if false; then true; else {away}; git push; fi",
            f"if false; then true; elif {away}; then git push; fi",
            f"if {away}; then git push; fi",
            f"for x in 1; do {away}; git push; done",
            f"while {away}; do git push; done",
            f"{{ {away}; git push; }}",
            f"({away}; git push)",
            f"go() {{ {away}; git push; }}; go",
            f"function go {{ {away}; }}; go; git push",
            f"case x in x) {away}; git push;; esac",
            f"command {away}; git push",
            f"if true; then pushd '{outside}'; git push; fi",
            # The first branch may be the one that ran.
            f"if true; then {away}; else {home}; fi; git push",
            f"{away}; if false; then {home}; fi; git push",
            f"{away}; ({home}); git push",
            # The next round and a later call start in the other folder.
            f"for x in 1 2; do git push; {away}; done",
            f"go() {{ git push; }}; {away}; go",
            "for x in 1 2; do cd ..; git push; done",
            f"pushd '{outside}'; {home}; popd; git push",
            # These may not move the rest of the command.
            f"{away}; [ -d nope ] && pushd '{self.repo}'; git push",
            f"{away}; true || command {home}; git push",
            f"{away}; true || {home}; git push",
            f"{away}; pushd '{self.repo}' | cat; git push",
            f"{away}; pushd -n '{self.repo}'; git push",
            f"{away}; echo time {home}; git push",
            f"if true; then >/dev/null {away}; git push; fi",
            f"if true; then > /dev/null {away}; git push; fi",
            f"{{ command -p {away}; git push; }}",
            f"if true; then noglob {away}; git push; fi",
            f"repeat 1 {away}; git push",
            f"time for x in 1 2; do git push; {away}; done",
            f"foreach x (1 2); git push; {away}; end",
            f"go ( ) {{ git push; }}; {away}; go",
        ):
            self.stops(command)
        for command in (
            f"if true; then {home}; git push; fi",
            f"for x in 1 2; do {home}; git push; done",
            f"({home} && git push)",
            f"{away}; {home}; git push",
            "grep for x; cd .; git push",
        ):
            self.guard(command, None)


def load_tests(loader, tests, pattern):
    names = [name for name in vars(GuardText) if name.startswith("test_")]
    return unittest.TestSuite(GuardText(name) for name in names)


if __name__ == "__main__":
    unittest.main()
