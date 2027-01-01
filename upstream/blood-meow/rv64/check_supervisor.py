"""Check a timed_boot capture of the supervisor rituals (kitchen or AOT)."""
from pathlib import Path
import re
import sys

# Exact return values: sleeper yielded, faulty child returned -1 and a
# diagnostic, root retained 7, sleeper ran again and completed with 0.
data = Path(sys.argv[1]).read_bytes()
scenario = sys.argv[2] if len(sys.argv) == 3 else 'supervisor'
fault = [(0, 1), (1, 1), (4, 1)]
if scenario == 'supervisor':
    output = b'1\n-1\nline 53 (drop): pop from empty list\n7\n'
    workers = fault
elif scenario in ('restart', 'decline', 'worker-spin'):
    retry = scenario != 'decline'
    # generation, slot, then the MEOW decision citing the boot-local ID
    diagnostic = b'line 103 (drop): pop from empty list\n'
    if scenario == 'worker-spin':
        diagnostic = b'line 103 (label): worker out of fuel\n'
    decision = 'restart' if retry else 'decline'
    output = b''.join(
        b'-1\n' + diagnostic + f'{i}\n2\n{decision} {i}\n'.encode()
        for i in range(1, 10 if retry else 2)
    )
    if retry:
        output += b'0\ndone\n'
    output += b'7\n' + diagnostic + b'1\n2\n1\n'
    workers = fault * 9 + [(0, 1), (1, 1), (5, 1)] if retry else fault
else:
    raise ValueError(scenario)
boot = re.match(rb'(0|[1-9][0-9]*)\n' + re.escape(output) +
                rb'awake 2\n0\n@clock:mtime:10000000\n@enqueue:recipe\n', data)
if not boot:
    raise ValueError(f"wrong supervisor transcript: {data[:160]!r}")

epoch = int(boot[1])
deadline = epoch + 1_000_000
expected = [
    (0, 2), (1, 2), (3, 2), (6, 2),  # enqueue, resume, yield, sleep
    *workers,
    (9, 0), (8, 0),                  # idle, interrupt
    (7, 2), (0, 2), (1, 2), (5, 2),  # wake, enqueue, resume, done
]
frames = data[boot.end():].splitlines(keepends=True)
if len(frames) != len(expected):
    raise ValueError("wrong number of supervisor events")
last = epoch
for frame, (kind, pid) in zip(frames, expected):
    match = re.fullmatch(rb'@([0-9]):([012]):(0|[1-9][0-9]{0,19})\n', frame)
    if not match or (int(match[1]), int(match[2])) != (kind, pid):
        raise ValueError(f"expected {kind}:{pid}, got {frame!r}")
    now = int(match[3])
    if not last <= now < 2**64:
        raise ValueError("invalid mtime ticks")
    if kind == 9 and now >= deadline:
        raise ValueError("supervisor missed the deadline before idle")
    if kind == 8 and now < deadline:
        raise ValueError("early timer interrupt")
    if kind == 7:
        # Same <1 ms virtual-time tolerance as check_keywait.py.
        late = now - deadline
        if not 0 <= late < 10_000:
            raise ValueError(f"PID 2 woke {late} ticks after its deadline")
    last = now
print(f"PASS {scenario}: root kept 7, PID 2 woke {late} ticks late and finished")
