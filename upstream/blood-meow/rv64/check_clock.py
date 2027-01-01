"""One clock ritual, both execution paths. Ticks are not CPU cycles."""
from pathlib import Path
import re
import sys

prefix = b'work 1\nwork 2\nawake 2\nawake 3\nawake 1\nidle\n@clock:mtime:10000000\n@enqueue:recipe\n'
expected = [(0, pid) for pid in range(1, 5)]
for pid in (1, 2, 3):
    expected.extend([(1, pid), (3, pid), (6, pid)])
expected.extend([(1, 4), (3, 4), (0, 4), (1, 4), (5, 4)])
for pid in (2, 3, 1):
    expected.extend([(9, 0), (8, 0), (7, pid), (0, pid), (1, pid), (5, pid)])

data = Path(sys.argv[1]).read_bytes()
if not data.startswith(prefix):
    raise ValueError("wrong clock transcript or missing timebase")
frames = data[len(prefix):].splitlines(keepends=True)
if len(frames) != len(expected):
    raise ValueError("wrong number of clock events")
last = 0
alarms = 0
lower = None
for frame, (kind, pid) in zip(frames, expected):
    m = re.fullmatch(rb'@([0-9]):([0-4]):(0|[1-9][0-9]{0,19})\n', frame)
    if not m or tuple(map(int, m.groups()[:2])) != (kind, pid):
        raise ValueError(f"expected {kind}:{pid}, got {frame!r}")
    now = int(m[3])
    if not last <= now < 2**64:
        raise ValueError("bad tick count")
    if (kind, pid) == (0, 4) and lower is None:
        # MEOW reads its common epoch after the final initial enqueue.
        lower = now
    if kind == 8:
        alarms += 1
        if now < lower + alarms * 1_000_000:
            raise ValueError("early timer interrupt")
    last = now
print("PASS clock: two worker turns, three alarms, wake 2 3 1")
