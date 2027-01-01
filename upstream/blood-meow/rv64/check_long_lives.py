"""Check the full UART capture of a single long-lives boot."""
from pathlib import Path
import re
import sys

rounds = 20
period = 120_000_000
wrap = 1 << 30
diagnostic = b"line 201 (label): worker out of fuel\n"  # cartridge line, not MASM

data = Path(sys.argv[1]).read_bytes()
transcript, marker, trace = data.partition(b"@clock:mtime:10000000\n@enqueue:recipe\n")
lines = transcript.splitlines(keepends=True)
frames = trace.splitlines(keepends=True)
if not marker or len(lines) != 6 * rounds + 8 or len(frames) != 7 * rounds + 3:
    raise ValueError("incomplete boot, extra output, or dropped events")

last = 0


def event(kind, pid):
    global last
    frame = frames.pop(0)
    match = re.fullmatch(rb"@([0-9]):([02]):(0|[1-9][0-9]{0,19})\n", frame)
    if not match or tuple(map(int, match.groups()[:2])) != (kind, pid):
        raise ValueError(f"expected {kind}:{pid}, got {frame!r}")
    now = int(match[3])
    if not last <= now < 2**64:
        raise ValueError("invalid hardware clock")
    last = now
    return now


start = event(0, 2)
worst = 0
for i in range(1, rounds + 1):
    # sys9 falls between resume and yield. Lift its wrapped reading into
    # that exact interval, not the later time the supervisor went idle.
    resume = event(1, 2)
    yielded = event(3, 2)
    tick = lines.pop(0)
    if not re.fullmatch(rb"(0|[1-9][0-9]{0,9})\n", tick) or int(tick) >= wrap:
        raise ValueError(f"round {i}: invalid sys9 reading")
    epoch = resume + (int(tick) - resume) % wrap
    if epoch > yielded or yielded - resume >= wrap:
        raise ValueError(f"round {i}: sys9 does not match the sleeper's turn")
    deadline = epoch + period

    # PID 2 holds slot 1. Every clean return and spin consumes a fresh
    # generation in slot 2. A spin alone consumes a fault number.
    expected = b"-1\n" + diagnostic + f"{5001*i}\n2\n{i}\n".encode()
    if b"".join(lines[:5]) != expected:
        raise ValueError(f"round {i}: wrong fault, slot, generation, or number")
    del lines[:5]

    event(6, 2)
    if event(9, 0) >= deadline or event(8, 0) < deadline:
        raise ValueError(f"round {i}: missed deadline or early alarm")
    late = event(7, 2) - deadline
    if not 0 <= late < 10_000:
        raise ValueError(f"round {i}: PID 2 woke {late} ticks late")
    worst = max(worst, late)
    event(0, 2)

event(1, 2)
elapsed = event(5, 2) - start
if elapsed <= 2**31:
    raise ValueError("did not cross the old clock horizon")
# Final clean worker yielded and finished. First fault still names the
# original generation, second is gone, and root still holds its sentinel.
if b"".join(lines) != b"1\n0\n" + diagnostic + b"5001\n2\n1\n0\n7\n":
    raise ValueError("bad final admission, retained history, or root sentinel")
print(f"PASS: 100000 clean + 20 spins + final clean, {elapsed} ticks, "
      f"PID 2 woke 20 times (worst {worst} ticks late)")
