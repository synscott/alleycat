"""Type at the prompt, waiting for the guest instead of the host's clock.

Jobs get turns on the guest's seconds. So each kill is sent on the first wiped
and redrawn prompt after `hello` starts: she has had one silent turn by then and
is parked inside a call with her greeting on the stack.

usage: type_jobs.py KITCHEN BOOT
"""
import os, select, subprocess, sys, time

REDRAWN = b"\r" + b" " * 11 + b"\rcuriosity> "


class Prompt:
    def __init__(self, kitchen, boot):
        self.guest = subprocess.Popen(["sh", "rv64/boot.sh", kitchen, boot],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.seen, self.mark = b"", 0

    def until(self, text):
        """Read until text appears after what was last waited for."""
        end = time.monotonic() + 20
        while (at := self.seen.find(text, self.mark)) < 0:
            ready = select.select([self.guest.stdout], [], [], max(0, end - time.monotonic()))[0]
            more = os.read(self.guest.stdout.fileno(), 4096) if ready else b""
            assert more, f"never saw {text!r} after {self.seen[self.mark:]!r}"
            self.seen += more
        passed, self.mark = self.seen[self.mark:at], at + len(text)
        return passed

    def type(self, line):
        self.guest.stdin.write(line.encode() + b"\n")
        self.guest.stdin.flush()
        self.until(line.encode() + b"\n")


p = Prompt(*sys.argv[1:])
p.until(b"curiosity> ")
p.type("spawn hello2")
p.until(b"job 1, hello2\n")
p.until(b"counter\n1\njob 1, hello2 is done\n")

# Job 1 is over, and job 2 has her slot. The old number misses, and hello still
# owes both her lines.
p.type("spawn hello")
p.until(b"job 2, hello\ncuriosity> ")
assert not p.until(REDRAWN), "hello spoke on her first turn"
p.type("kill 1")
p.until(b"no such job. try ps\n")
p.type("ps")
p.until(b"job 2, hello\n")
p.until(b"Hello, butterfly!\nhello done\njob 2, hello is done\n")

# Nor does anything but her whole number stop job 3. All six lines are sent at
# once, well inside her second.
p.type("spawn hello")
p.until(b"job 3, hello\ncuriosity> ")
assert not p.until(REDRAWN), "hello spoke on her first turn"
p.guest.stdin.write(b"kill 3 1\nkill 3 x\nkill 33\nkill 3x\nkill 3000000000\nkill 3  \n")
p.guest.stdin.flush()
for _ in range(5):
    p.until(b"no such job. try ps\n")
p.until(b"job 3, hello stopped\n")

# Watch a job that says nothing for three more turns. hello must not speak.
p.type("spawn nap")
p.until(b"job 4, nap\ncuriosity> ")
assert not p.until(REDRAWN) and not p.until(REDRAWN) and not p.until(REDRAWN)
p.type("kill 4")
p.until(b"job 4, nap stopped\n")

# A word that starts with a digit is no command, and the prompt is still there.
p.type("1uptime")
p.until(b"i don't know that one. try help\n")
p.type("ps")
p.type("quit")
p.until(b"goodnight!\n")
assert p.guest.wait(10) == 0
print("PASS background jobs: a stale number misses, a current one stops")
