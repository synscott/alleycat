"""Boot an unchanged experimental kitchen with different MEOW supervisors."""
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def assemble(name, source):
    path = work / (name + ".masm")
    path.write_text(source)
    target = work / (name + ".meow")
    target.write_bytes(subprocess.check_output([assembler, "-a", path]))
    return target


def boot(root, first, order, outcome):
    archive = work / "boot"
    log = work / "traps"
    subprocess.run([sys.executable, "tools/pack_archive.py", archive,
                    f"root={root}", f"mochi={first}", f"tofu={tofu}"], check=True)
    out = subprocess.check_output([
        "qemu-system-riscv64", "-machine", "virt", "-smp", "1", "-m", "128M",
        "-bios", "none", "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-nic", "none", "-kernel", kernel, "-initrd", archive,
        "-icount", "shift=0,align=off,sleep=off", "-d", "int", "-D", log,
    ], stdin=subprocess.DEVNULL, timeout=10, text=True)
    # One trap per turn, plus the supervisor's own alarm after both retire.
    traps = re.findall(r"desc=(\w+)", log.read_text())
    lines = out.splitlines()
    check(lines[-6:-2] == ["-1", "supervisor awake", "@clock:mtime:10000000",
                           "@enqueue:recipe"], out)
    check(lines[-2].startswith("@9:0:") and lines[-1].startswith("@8:0:"), out)
    turns = lines[:-6]
    check(len(traps) == len(turns)+1 and traps[-1] == "m_timer", log.read_text())
    answers = {"mochi": outcome, "tofu": "done 20100"}
    ready = list(order)
    paused = set()
    for line, trap in zip(turns, traps):
        name, result = line.split(" ", 1)
        check(ready and name == ready.pop(0), out)
        if result == "paused":
            check(trap == "m_timer", line)
            paused.add(name)
            ready.append(name)
        else:
            check(trap == "user_ecall" and result == answers[name], line)
    check(not ready and "tofu" in paused, out)
    if outcome.startswith("done"):
        check(turns[:2] == [name+" paused" for name in order], out)
    if outcome == "fault 1":
        check("mochi paused" in turns, out)
    print("PASS U turns:", *order, "=>", outcome, "/ done 20100;", len(turns)-2, "timer cuts")


with TemporaryDirectory() as tmp:
    work = Path(tmp)
    kernel, assembler = work / "kernel.bin", work / "meow"
    subprocess.run(["sh", "rv64/protection/build-slices.sh", kernel], check=True)
    subprocess.run(["./build.sh", assembler], check=True)
    recipes = Path("tests/slices")
    supervisor = (recipes / "supervisor.masm").read_text()
    root = assemble("root", supervisor)
    # Swap the two scheduling blocks' data references, not branch labels.
    start, end = supervisor.index("label 1\n"), supervisor.index("label 3\n")
    swapped = re.sub(r"^(global|save|num) ([12])$", lambda m: m[1]+" "+str(3-int(m[2])),
                     supervisor[start:end], flags=re.M)
    reverse = assemble("reverse", supervisor[:start]+swapped+supervisor[end:])
    mochi = assemble("mochi", (recipes / "mochi.masm").read_text())
    tofu = assemble("tofu", (recipes / "tofu.masm").read_text())
    order = ["mochi", "tofu"]
    boot(root, mochi, order, "done 5050")
    boot(reverse, mochi, order[::-1], "done 5050")
    boot(root, assemble("spin", "label 1\njump 1\n"), order, "fault 1")
    boot(root, assemble("overflow", "num 2147483647\nnum 1\nadd\nret\n"), order, "fault 3")
