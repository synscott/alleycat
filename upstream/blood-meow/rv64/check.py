"""Compare guest cycles only for order. A cycle isn't a nanosecond."""
from pathlib import Path
import re
import sys

KINDS = "enqueue resume cancel yield fault done".split()
FRAME = re.compile(rb"@([0-5]):(0|[1-9][0-9]{0,19}):(0|[1-9][0-9]{0,19})\n")


def check(serial, boot, reference):
    if not serial.startswith(boot):
        raise ValueError("boot mismatch")
    rows = []
    last = 0
    pos = len(boot)
    marker = b"@enqueue:recipe\n"
    if reference:
        if not serial.startswith(marker, pos):
            raise ValueError("missing enqueue provenance")
        pos += len(marker)
    while pos < len(serial):
        match = FRAME.match(serial, pos)
        if not match:
            raise ValueError(f"invalid event at byte {pos}")
        kind, pid, cycle = map(int, match.groups())
        if pid >= 2**64 or cycle >= 2**64 or cycle < last:
            raise ValueError("out-of-range PID or invalid cycle counter")
        last = cycle
        rows.append(f"{KINDS[kind]}\t{pid}")
        pos = match.end()
    if rows != reference.decode("ascii").splitlines():
        raise ValueError("event order mismatch")
    return len(rows)


if __name__ == "__main__":
    data, boot, expected = (Path(path).read_bytes() for path in sys.argv[1:])
    count = check(data, boot, expected)
    print(f"PASS {len(boot)} boot bytes, {count} events")
