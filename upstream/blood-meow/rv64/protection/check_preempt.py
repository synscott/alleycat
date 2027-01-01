"""Check dispatch against QEMU's trap PCs and translated-block entry PCs."""
import re
import subprocess
import sys
from pathlib import Path


def check(condition, message):
    if not condition:
        raise SystemExit(message)


elf, trace, serial = map(Path, sys.argv[1:])
symbols = {}
for line in subprocess.check_output(["nm", elf], text=True).splitlines():
    fields = line.split()
    if len(fields) == 3 and fields[2].startswith("worker_"):
        symbols[fields[2]] = int(fields[0], 16)

entry = {k: symbols["worker_" + k.lower()] for k in "AB"}
pages = {pc >> 12: k for k, pc in entry.items()}
check(len(pages) == 2, "workers must have distinct code pages")
resume = entry.copy()
turn = "A"
running = None
ticks = dict.fromkeys("AB", 0)
expected = []
sums = {"A": sum(range(1, 10001)), "B": sum(range(1, 12001))}

with trace.open() as log:
    for line in log:
        # The first worker block after mret must start at the exact saved
        # instruction, not the next one, the loop head or the other worker.
        block = re.search(r"Trace \d+: .*?\[[^/]+/([0-9a-f]+)/", line)
        if block:
            pc = int(block[1], 16)
            worker = pages.get(pc >> 12)
            if not worker:
                continue
            if running is None:
                check(worker == turn and pc == resume[worker],
                      f"wanted {turn} at its saved PC, ran {worker} at {pc:#x}")
                running = worker
            check(running == worker, "worker changed without a trap")
            continue
        trap = re.search(r"async:(\d+), cause:([0-9a-f]+), epc:0x([0-9a-f]+)", line)
        if not trap:
            continue
        pc = int(trap[3], 16)
        check(running and pages.get(pc >> 12) == running, line)
        kind = (int(trap[1]), int(trap[2], 16))
        name = "worker_" + running.lower()
        if kind == (1, 7):  # machine timer
            check(symbols[name + "_loop"] <= pc < symbols[name + "_done"], line)
            ticks[running] += 1
            resume[running] = pc
            expected.append(f"{running} U timer pc={pc:#010x}")
        else:
            check(kind == (0, 8) and pc == symbols[name + "_done"], line)
            check(all(ticks.values()), "worker finished before both were interrupted")
            del resume[running]
            expected.append(f"{running} U done sum={sums[running]}")
        other = "B" if running == "A" else "A"
        turn = other if other in resume else running
        running = None

check(not resume, "missing worker completion in QEMU trace")
check(serial.read_text().splitlines() == expected + ["PASS preempt"],
      "serial output disagrees with QEMU traps or expected sums")
print(f"PASS exact timer resumes: A={ticks['A']} B={ticks['B']}")
