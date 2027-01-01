"""Exercise the built CLI only, with the bundled Julia boot and synthetic programs."""
import json
from pathlib import Path
import subprocess
import sys

if not __debug__:
    raise RuntimeError("test assertions must be enabled")
work = Path(sys.argv[1]).resolve()
julia = Path("MEOW/julia.meow")
boot = Path("MEOW/boot.txt").read_bytes()


def run(*args, reject=False):
    proc = subprocess.run([work / "meow", *args], capture_output=True, timeout=10)
    if reject:
        assert proc.returncode > 0, (args, proc.returncode, proc.stderr)
        assert not proc.stdout, (args, "unexpected stdout", proc.stdout)
        assert proc.stderr.strip() and b"Julia Child OS" not in proc.stderr, (args, proc.stderr)
    else:
        assert proc.returncode == 0, (args, proc.returncode, proc.stderr)
    return proc


def assemble(name, program):
    src = work / (name + ".masm")
    src.write_text(program, encoding="utf-8")
    out = work / (name + ".meow")
    out.write_bytes(run("-a", src).stdout)
    return out


def check_program(path):
    compiled = run("-a", path.with_suffix(".masm")).stdout
    assert compiled and compiled == path.read_bytes(), path
    listing = run("-d", path).stdout
    assert listing.strip(), path
    rebuilt = assemble("roundtrip", listing.decode("utf-8"))
    # Blank lines are not present in disassembly.
    assert rebuilt.read_bytes().splitlines() == [r for r in compiled.splitlines() if r.strip()], path


check_program(julia)
assert run(julia).stdout == boot
wait = Path("probes/wait.meow")
resume = Path("probes/resume.meow")
for probe in (wait, resume):
    check_program(probe)
    assert run("-a", "--probe", probe.with_suffix(".masm")).stdout == probe.read_bytes()

# Ari's reference projection, dropping machine-dependent timestamps.
expected = []
for line in Path("tests/julia.tsv").read_text(encoding="ascii").splitlines():
    event, pid = line.split("\t")
    expected.append((event, int(pid)))
assert len(expected) == 26
trace = run("trace", julia, wait)
assert trace.stderr == boot, trace.stderr
events = [json.loads(line) for line in trace.stdout.splitlines()]
assert all(type(e["pid"]) is int for e in events)
times = [e["t_ns"] for e in events]
assert all(type(t) is int and t >= 0 for t in times) and times == sorted(times)
actual = [(e["event"], e["pid"]) for e in events]
assert actual == expected, actual

for event in events:
    if event["event"] == "enqueue":
        assert event["enqueue_source"] == "recipe", event
    else:
        assert "enqueue_source" not in event, event

# Moving the process table and ready queue must not change scheduler events.
slots = {"global 1": "global 6", "save 1": "save 6", "global 2": "global 7", "save 2": "save 7"}
lines = julia.with_suffix(".masm").read_text(encoding="utf-8").splitlines()
assert slots.keys() <= set(lines)
moved = assemble("moved", "\n".join(slots.get(line, line) for line in lines) + "\n")
relocated = run("trace", moved, wait)
assert relocated.stderr == boot
assert [(e["event"], e["pid"]) for e in map(json.loads, relocated.stdout.splitlines())] == expected

# A vector in global 2 is just a vector, even for append, remove and shift.
scratch = assemble("scratch", """vector
save 2
global 2
num 7
append
global 2
num 7
remove
global 2
num 8
append
global 2
shift
say
ret
""")
quiet = run("trace", scratch, wait)
assert quiet.stdout == b"" and quiet.stderr == b"8\n"

# A bound handle keeps its PID across yield. A second resume after completion
# returns zero without inventing another turn. No queue or process table here.
bound = assemble("bound", """num 2147483647
num 1
num 0
fiber
sys7
num 2147483647
sys5
dup
resume
say
num 2147483647
sys5
dup
resume
say
resume
say
ret
label 1
yield
ret
""")
turns = run("trace", bound, wait)
assert turns.stderr == b"1\n0\n0\n"
assert [(e["event"], e["pid"]) for e in map(json.loads, turns.stdout.splitlines())] == [
    (event, 2147483647) for event in ("enqueue", "resume", "yield", "enqueue", "resume", "done")
]

for op in ("sys5", "sys6", "sys7"):
    for pid in ("num 0", "num 0\nnum 1\nsub", "num 2147483648", 'text "1"'):
        handle = "num 1\nnum 0\nfiber\n" if op == "sys7" else ""
        bad = assemble("bad-pid", f"{pid}\n{handle}{op}\nret\nlabel 1\nret\n")
        assert b"expected PID in 1..2147483647" in run(bad, reject=True).stderr
    assert b"pop from empty list" in run(assemble("missing", op + "\n"), reject=True).stderr
bad_handle = assemble("bad-handle", "num 1\nnum 1\nsys7\n")
assert b"expected fiber" in run(bad_handle, reject=True).stderr
closed = assemble("closed", "num 2\nnum 1\nnum 0\nfiber\ndup\nresume\ndrop\nsys7\nret\nlabel 1\nret\n")
assert b"expected inactive live fiber" in run(closed, reject=True).stderr
active = assemble("active", "num 1\nnum 0\nfiber\ndup\nsave 0\nresume\nsay\nsay\nret\nlabel 1\nnum 2\nglobal 0\nsys7\n")
assert run(active).stdout == b"-1\nline 13 (sys7): expected inactive live fiber\n"

# A syscall named ret would disassemble as a core return, losing its number.
shadow = subprocess.run(["awk", "-f", "parser/syscalls.awk"],
                        input=b"#sys\tworkload\tprobe\n41\tret\t-\n", capture_output=True)
assert shadow.returncode != 0 and b"row 2" in shadow.stderr, shadow

# Workloads and probes share numbers, not syscall names. The assembler selects
# a vocabulary, not a verifier: even unassigned numbers must still round trip.
workload_names = {
    **dict(enumerate("fault_info fault_text worker retire wait_key record_enqueue record_cancel bind "
                     "clock ticks idle after record_sleep record_wake key".split())),
    **dict(enumerate("post take endpoint grant yield_value resume_with".split(), 16)),
    **dict(enumerate("images image_name launch text_byte kill slice emit lt bytes give image_grant".split(), 32)),
    **dict(enumerate("sectors scratch_get scratch_put scratch_read scratch_write flush "
                     "read_sector write_sector".split(), 224)),
    240: "run_slice",
}
probe_names = dict(enumerate("event_tag event_time count_event histogram record_event save_time take_time".split(), 9))
numbers = [f"sys{i}" for i in range(256)]
numeric = assemble("numbers", "\n".join(numbers) + "\n")
listing = numbers.copy()
listing[38:41] = ["emit", "lt", "bytes"]  # established plain -d spellings
assert run("-d", numeric).stdout == ("\n".join(listing) + "\n").encode()

for names, mode, other in ((workload_names, "--workload", "--probe"),
                           (probe_names, "--probe", "--workload")):
    run("-a", mode, reject=True)
    run("-d", mode, reject=True)
    assert run("-a", mode, numeric.with_suffix(".masm")).stdout == numeric.read_bytes()
    named = run("-d", mode, numeric).stdout
    assert named == "".join(names.get(i, op) + "\n" for i, op in enumerate(numbers)).encode(), mode
    source = work / "aliases.masm"
    source.write_bytes(named)
    assert run("-a", mode, source).stdout == numeric.read_bytes(), mode
    if mode == "--workload":
        assert run("-a", source).stdout == numeric.read_bytes()
    for name in names.values():
        source.write_text(name + "\n")
        assert f"{source}:1: {name} belongs to {mode}".encode() in run("-a", other, source, reject=True).stderr
        if other == "--workload":
            run("-a", source, reject=True)
        source.write_text(name + " 1\n")
        run("-a", mode, source, reject=True)

# sys16 ... sys255 take four words, high nibble first; sys0 ... sys15 keep three.
wide = assemble("wide", "sys15\nsys16\nsys255\nret\n")
assert wide.read_bytes().splitlines()[:3] == [
    b"MEOW MEOW MEOW",
    b"MEOW MEOW meoW meow",
    b"MEOW MEOW MEOW MEOW",
], wide.read_bytes()
assert run("-d", wide).stdout == b"sys15\nsys16\nsys255\nret\n"
for words in (b"MEOW MEOW meow meoW\n", b"MEOW MEOW meoW meow meow\n"):
    odd = work / "odd.meow"
    odd.write_bytes(words)  # a zero high nibble, or a fifth word
    run("-d", odd, reject=True)
# No call has a four-word number yet: the hosted VM refuses it when reached.
unknown = run(assemble("unknown", "sys16\nret\n"), reject=True)
assert b"line 1: unsupported system instruction" in unknown.stderr, unknown.stderr

stats = json.loads(run("stats", julia, wait).stdout)
assert stats["counts"] == [9, 8, 1, 5, 1, 2], stats
assert stats["waiting"] == 0 and stats["lost"] == 0, stats
assert isinstance(stats["buckets"], list)
assert all(type(n) is int and n >= 0 for n in stats["buckets"]), stats
assert sum(stats["buckets"]) == 8, stats

# bpfel: load event kind, assume true, skip the false assignment if kind==1, exit.
raw = run("bpf", resume).stdout
assert len(raw) == 40 and raw == bytes.fromhex("""
    61 12 00 00 00 00 00 00
    b7 00 00 00 01 00 00 00
    15 02 01 00 01 00 00 00
    b7 00 00 00 00 00 00 00
    95 00 00 00 00 00 00 00
"""), raw.hex()
run("bpf", wait, reject=True)
run("bpf", assemble("bad-bpf", "sys9\nnum 1\neq\nret\ndrop\n"), reject=True)

# A zero-event workload must not hide an invalid probe. Marker detects execution.
marker = assemble("marker", 'text "Julia Child OS"\nsay\nret\n')
assert run(marker).stdout == b"Julia Child OS\n"
for name, program in {
    "backedge": "label 1\nsys9\nunless 1\nret\n",
    "branch-underflow": "sys9\nunless 1\nret\nlabel 1\ndrop\nret\n",
    "yield": "yield\nret\n",
    "falloff": "num 1\ndrop\n",
}.items():
    bad = assemble(name, program)
    for mode in ("trace", "stats"):
        rejected = run(mode, marker, bad, reject=True)
        assert b"invalid probe" in rejected.stderr, rejected.stderr

# Explicit mode and optional library directory are independent. A library
# inherits the caller's vocabulary; a misplaced name points at its own file.
shelf = work / "symbolic"
shelf.mkdir(exist_ok=True)
recipe = work / "caller.masm"
recipe.write_text('adopt "timer"\ncall timer.read\nret\n')
library = shelf / "timer.masm"
for mode, other, mnemonic in (("--workload", "--probe", "ticks"),
                              ("--probe", "--workload", "event_tag")):
    library.write_text(f"label timer.read\n{mnemonic}\nret\n")
    named = run("-a", mode, recipe, shelf).stdout
    err = run("-a", other, recipe, shelf, reject=True).stderr
    assert f"{library}:2: {mnemonic} belongs to {mode}".encode() in err, err
    library.write_text("label timer.read\nsys9\nret\n")
    assert named == run("-a", mode, recipe, shelf).stdout

print("PASS CLI: boot, round trips, 26 scheduler events, wait stats, bpfel bytes, verifier refusals")
