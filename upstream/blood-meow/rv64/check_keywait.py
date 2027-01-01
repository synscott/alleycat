"""A cat waiting for a key must not stop the sleepers waking on time."""
from pathlib import Path
import re
import sys

prefix = b'awake 2\nawake 3\nawake 1\nno key\nidle\n@clock:mtime:10000000\n@enqueue:recipe\n'
delay = {1: 3_000_000, 2: 1_000_000, 3: 2_000_000}  # ticks, from clock.masm
late = 10_000  # 1 ms at 10 MHz

data = Path(sys.argv[1]).read_bytes()
if not data.startswith(prefix):
    raise ValueError(f"wrong key-wait transcript: {data[:80]!r}")
epoch = None
naps = 0
woke = {}
for frame in data[len(prefix):].splitlines():
    m = re.fullmatch(rb'@([0-9]):([0-4]):([0-9]+)', frame)
    if not m:
        raise ValueError(f"bad frame {frame!r}")
    kind, pid, now = map(int, m.groups())
    if (kind, pid) == (0, 4) and epoch is None:
        epoch = now  # last initial enqueue; MEOW reads its epoch just after
    if (kind, pid) == (6, 4):
        naps += 1
    if kind == 7:
        woke[pid] = now
if naps != 8:
    raise ValueError(f"the cook napped {naps} times between checks, expected 8")
for pid, ticks in delay.items():
    lateness = woke[pid] - (epoch + ticks)
    if not 0 <= lateness < late:
        raise ValueError(f"PID {pid} woke {lateness} ticks after its deadline")
print("PASS key wait: nine checks, eight naps, sleepers woke 2 3 1 within 1 ms")
