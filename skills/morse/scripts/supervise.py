"""Run one provider with a deadline and stop its whole process tree before returning.

Exit 70 means the tree may still be running, so the caller must not restore files under it.
"""

import os
import secrets
import select
import signal
import subprocess
import sys
import time
from collections import namedtuple

TIMED_OUT = 142
UNCERTAIN = 70
POLL_SECONDS = 0.2
SCAN_SECONDS = 1
GRACE_SECONDS = 3
KILL_SECONDS = 5
PS_ATTEMPTS = 3
PS_TIMEOUT_SECONDS = 5

Process = namedtuple("Process", "parent group is_zombie start command")


def ps(*args):
    """Return the output lines, or None when ps did not work."""
    for _ in range(PS_ATTEMPTS):
        try:
            result = subprocess.run(
                ["/bin/ps", *args],
                capture_output=True,
                timeout=PS_TIMEOUT_SECONDS,
                env={"LC_ALL": "C"},
                check=False,
            )
            if result.returncode == 0:
                return result.stdout.decode(errors="replace").splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
        time.sleep(0.1)
    return None


def processes(show_environment):
    """Take one consistent picture of all processes, or None."""
    fields = "pid=,ppid=,pgid=,stat=,lstart=,command="
    lines = ps("-axEwwo" if show_environment else "-axo", fields)
    if lines is None:
        return None
    table = {}
    for line in lines:
        parts = line.split(None, 9)
        if len(parts) < 9 or not all(p.isdigit() for p in parts[:3]):
            continue  # The tail of a command that contains a newline.
        pid, parent, group = map(int, parts[:3])
        command = parts[9] if len(parts) > 9 else ""
        is_zombie = parts[3].startswith("Z")
        start = " ".join(parts[4:9])
        table[pid] = Process(parent, group, is_zombie, start, command)
    return table if os.getpid() in table else None


def start_of(pid):
    lines = ps("-o", "lstart=", "-p", str(pid))
    return " ".join(lines[0].split()) if lines else None


class Tree:
    """The provider and its descendants. A process is its pid together with its start time."""

    def __init__(self, root, marker):
        # The root stays unreaped until the tree is stopped, so its pid cannot be reused.
        self.root = root
        self.marker = marker
        self.known = {}

    def scan(self, find_detached=False):
        """Return the running members, or None when the picture is unavailable."""
        table = processes(find_detached)
        if table is None or self.root not in table:
            return None
        # Only members verified in this same picture can vouch for others.
        verified = {
            pid
            for pid, start in self.known.items()
            if pid in table and table[pid].start == start
        } | {self.root}
        if find_detached:
            verified |= {p for p, row in table.items() if self.marker in row.command}
        while True:
            # Every group of a member was created inside the provider's session.
            groups = {table[pid].group for pid in verified} - {os.getpgrp()}
            found = {
                pid
                for pid, row in table.items()
                if pid not in verified
                and (row.parent in verified or row.group in groups)
            }
            if not found:
                break
            verified |= found
        verified.discard(os.getpid())
        self.known = {
            pid: table[pid].start for pid in verified if not table[pid].is_zombie
        }
        return list(self.known)

    def send(self, pid, number):
        """Signal a member only while its identity is certain."""
        if pid != self.root and start_of(pid) != self.known.get(pid):
            return
        try:
            os.kill(pid, number)
        except (ProcessLookupError, PermissionError):
            pass  # The next scan decides whether it is gone.

    def stop(self):
        """Return True only when a scan confirms that no member is running."""
        for number, seconds in (
            (signal.SIGTERM, GRACE_SECONDS),
            (signal.SIGKILL, KILL_SECONDS),
        ):
            deadline = time.monotonic() + seconds
            signalled = set()
            while time.monotonic() < deadline:
                members = self.scan(find_detached=True)
                if members == []:
                    return True
                # Without a picture only the owned child is certain.
                for pid in [self.root] if members is None else members:
                    if pid not in signalled:
                        signalled.add(pid)
                        self.send(pid, number)
                time.sleep(POLL_SECONDS)
        return False


class ExitWatch:
    """Notice the exit without reaping the process."""

    def __init__(self, pid):
        self.queue = select.kqueue()
        self.has_exited = False
        event = select.kevent(
            pid, select.KQ_FILTER_PROC, select.KQ_EV_ADD, select.KQ_NOTE_EXIT
        )
        try:
            self.queue.control([event], 0)
        except ProcessLookupError:
            self.has_exited = True

    def wait(self, seconds):
        if not self.has_exited:
            self.has_exited = bool(self.queue.control(None, 1, seconds))
        return self.has_exited


def supervise(provider, tree, timeout, received):
    deadline = time.monotonic() + timeout if timeout else float("inf")
    next_scan = 0
    is_late = False
    watch = ExitWatch(provider.pid)
    while not (received or is_late or watch.wait(POLL_SECONDS)):
        is_late = time.monotonic() > deadline
        if time.monotonic() > next_scan:
            tree.scan()
            next_scan = time.monotonic() + SCAN_SECONDS
    if not tree.stop():
        print("supervise: the process tree may still be running", file=sys.stderr)
        return UNCERTAIN
    code = provider.wait(KILL_SECONDS)
    if received:
        return 128 + received[0]
    if is_late:
        return TIMED_OUT
    # Keep the codes above 127 and 70 for the supervisor itself.
    return code if 0 <= code < 128 and code != UNCERTAIN else 1


def main(timeout, command):
    received = []
    # Installed before the start: the provider gets default handlers back on exec.
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda caught, frame: received.append(caught))
    token = secrets.token_hex(16)
    try:
        provider = subprocess.Popen(
            command, env={**os.environ, "MORSE_RUN": token}, start_new_session=True
        )
    except OSError as error:
        print("supervise:", error, file=sys.stderr)
        return 127
    try:
        tree = Tree(provider.pid, "MORSE_RUN=" + token)
        return supervise(provider, tree, timeout, received)
    except Exception as error:  # Any defect here must read as "still running".
        print("supervise:", repr(error), file=sys.stderr)
        os.kill(provider.pid, signal.SIGKILL)
        return UNCERTAIN


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), sys.argv[2:]))
