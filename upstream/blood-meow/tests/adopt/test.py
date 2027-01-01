"""`adopt` in the assembler: private labels, one copy of each library, clear refusals."""
from pathlib import Path
import random
import subprocess
import sys

if not __debug__:
    raise RuntimeError("test assertions must be enabled")
meow = Path(sys.argv[1]).resolve()
work = Path(sys.argv[2]).resolve() / "adopt"
shelf = work / "shelf"
shelf.mkdir(parents=True)


def run(*args):
    return subprocess.run([meow, *args], capture_output=True, timeout=10)


here = Path(__file__).parent
built = run("-a", here / "main.masm")
assert built.returncode == 0, built.stderr
(work / "main.meow").write_bytes(built.stdout)
assert run(work / "main.meow").stdout == b"6\n30\n10\n0\n"
listing = run("-d", work / "main.meow").stdout.decode().splitlines()
# Each library is in the image once, after the recipe, and only numbers are left.
assert listing.count("sub") == 1, listing
labels = [row for row in listing if row.startswith("label ")]
assert labels == [f"label {n}" for n in (8, 7, 9, 10, 11, 12, 13, 14, 15)], labels


def put(path, text):
    path.write_text(text.replace(";", "\n") + "\n")


def build(text, *more):
    put(work / "try.masm", text)
    return run("-a", work / "try.masm", *more)


put(shelf / "far.masm", "label far.one;num 1;ret")
put(work / "near.masm", "label near.one;num 1;ret;label secret;ret")
put(shelf / "near.masm", "label near.one;num 2;ret")


def says(text, want):
    ran = build(text, shelf)
    assert ran.returncode == 0, (text, ran.stderr)
    (work / "try.meow").write_bytes(ran.stdout)
    assert run(work / "try.meow").stdout == want, text


says('adopt "far";call far.one;say;ret', b"1\n")
# Beside the recipe wins over the shelf.
says('adopt "near";call near.one;say;ret', b"1\n")
# Adopting twice in one recipe is adopting once.
says('adopt "near";adopt "near";call near.one;say;ret', b"1\n")
# Words work without any library, and never take a number the recipe uses.
says("num 4;call twice;say;jump end;label 9;ret;label twice;dup;add;ret;label end;ret", b"8\n")


def refused(text, want):
    ran = build(text, shelf)
    assert ran.returncode == 1 and not ran.stdout, (text, ran)
    assert ran.stderr.decode() == f"meow: {want}\n", (text, ran.stderr)


me = work / "try.masm"
assert build('adopt "far";ret').returncode == 1  # no shelf given
refused('adopt "gone";ret', f"I/O error: {shelf}/gone.masm")
refused("adopt far;ret", f'{me}:1: adopt takes a library name, like adopt "bytes"')
refused('adopt "../far";ret', f'{me}:1: adopt takes a library name, like adopt "bytes"')
refused("call far.one;ret", f'{me}:1: to use far.one, adopt "far" first')
refused('adopt "near";call near.secret;ret', f"{me}:2: there's no label called near.secret")
refused('adopt "near";call secret;ret', f"{me}:2: there's no label called secret")
refused("ret;label a;ret;label a;ret", f"{me}:4: there are two labels called a")
refused("call a b;ret", f"{me}:1: a b isn't a label")
refused('adopt "near";label near.two;ret', f"{me}:2: near.two belongs in near")
refused('adopt "near";call near.one', f"{me}:2: this would fall into the library after it; end with ret")
refused("# the last number;label 2147483647;ret;label a;ret", f"{me}:2: no label numbers left for words")
refused("num 1;nap;ret", "malformed input at 2")

for text, line, why in (
    ("# comment;;num 1;label bad.a;ret", 3, "a library starts with a label"),
    ("label bad.a;num 1", 2, "this would fall into the library after it; end with ret"),
    ("label bad.a;global 1;ret", 2, "a library can't use numbered globals; they belong to the recipe"),
    ("label bad.a;save 1;ret", 2, "a library can't use numbered globals; they belong to the recipe"),
    ("label bad.a;call 1;ret", 2, "a library's labels are words"),
    ("label bad.a;nap;ret", 2, "that isn't an instruction"),
    ("label bad.a;call near.one;ret", 2, 'to use near.one, adopt "near" first'),
):
    put(work / "bad.masm", text)
    refused('adopt "near";adopt "bad";ret', f"{work}/bad.masm:{line}: {why}")
# The bytes library against Python, on the hosted VM. match needs sys35, so RV64 tests it.
rng = random.Random(0xCA7)
for life in range(40):
    size = rng.choice((8, 64, 512, 1024))
    spots = {0, 1, 2, 3, size - 4, size - 3, size - 2, size - 1, *rng.sample(range(size), 8)}
    data = [bytearray(size), bytearray(size)]
    code, want = ['adopt "bytes"'], []
    for slot, page in enumerate(data):
        code += [f"num {size}", "bytes", f"store {slot}"]
        for i in spots:
            page[i] = data[0][i] if slot and life % 2 else rng.choice((0, 127, 128, 255, rng.randrange(256)))
            code += [f"load {slot}", f"num {i}", f"num {page[i]}", "put"]
    for at in (0, size - 4, rng.randrange(size - 3)):
        code += ["load 0", f"num {at}", "call bytes.u32le", "say", "say"]
        want += [int.from_bytes(data[0][at + 2 : at + 4], "little"), int.from_bytes(data[0][at : at + 2], "little")]
    for n in (0, 1, 11 if size > 11 else 7, size):
        x, y = rng.randrange(size - n + 1), rng.randrange(size - n + 1)
        if life % 2: y = x
        code += ["load 0", f"num {x}", "load 1", f"num {y}", f"num {n}", "call bytes.same", "say"]
        want.append(int(data[0][x : x + n] == data[1][y : y + n]))
    ran = build(";".join(code + ["ret"]), "MEOW/lib")
    assert ran.returncode == 0, ran.stderr
    (work / "try.meow").write_bytes(ran.stdout)
    got = run(work / "try.meow").stdout.decode().split()
    assert got == [str(n) for n in want], (life, got, want)
# Below 0, get counts from the end. A number or a run of bytes must not wrap around.
pages = 'adopt "bytes";num 4;bytes;save 0;' + "".join(f"global 0;num {i};num {b};put;" for i, b in enumerate((1, 2, 3, 128)))
minus = "num 0;num 1;sub"
for call in (f"global 0;{minus};call bytes.u16le", f"global 0;{minus};call bytes.u32le",
             f"global 0;{minus};global 0;num 0;num 2;call bytes.same", f"global 0;num 0;global 0;{minus};num 2;call bytes.same",
             f"global 0;num 1;global 0;num 1;{minus};call bytes.same"):
    ran = build(f"{pages}num child;num 0;fiber;resume;say;say;ret;label child;{call};ret", "MEOW/lib")
    (work / "try.meow").write_bytes(ran.stdout)
    status, how = run(work / "try.meow").stdout.decode().splitlines()
    assert status == "-1" and how.endswith("(fail): below 0"), (call, status, how)
# The last place that fits, and the first that doesn't.
says_last = f"{pages}global 0;num 2;call bytes.u16le;say;num child;num 0;fiber;resume;say;drop;ret;label child;global 0;num 3;call bytes.u16le;ret"
ran = build(says_last, "MEOW/lib")
(work / "try.meow").write_bytes(ran.stdout)
assert run(work / "try.meow").stdout == b"32771\n-1\n"
print("PASS adopt: one cat per name, private labels, near before shelf, and every refusal")
print("PASS bytes library: 40 pairs of pages against Python")
