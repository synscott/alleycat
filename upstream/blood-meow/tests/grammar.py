"""Both .meow readers against parser/meow.grammar.
usage: grammar.py MEOW [HOST_KITCHEN]   (from the repository root)
"""
import random
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

MEOW, *KITCHEN = sys.argv[1:]
WORK = tempfile.TemporaryDirectory()
SOURCE = Path(WORK.name, "case.meow")
COMPILE = ["awk", "-v", "lang=c", "-f", "parser/grammar.awk"]


def meow(*args, data=None):
    SOURCE.write_bytes(data)
    return subprocess.run([MEOW, *args, SOURCE], capture_output=True, timeout=20)


def compile_grammar(text):
    path = Path(WORK.name, "case.grammar")
    path.write_text(text)
    return subprocess.run([*COMPILE, path], capture_output=True, text=True, timeout=60)


# The C table is checked in, so a kitchen builds without awk.
grammar = Path("parser/meow.grammar").read_text()
made = compile_grammar(grammar)
assert made.returncode == 0, made.stderr
header = Path("rv64/grammar.h").read_text()
assert made.stdout == header, "rv64/grammar.h is stale: run parser/grammar.awk (see parser/meow.grammar)"

# Grammars the compiler has to refuse: one byte with two meanings, a rule that
# uses itself, a missing rule and a stray bracket.
for bad, why in [("file = 'a':0 | 'a':1 'b'", "could mean"), ("file = a\na = 'x' a", "uses itself"),
                 ("file = nope", "unknown"), ("file = ('a'", "missing )"), ("file = 'a' )", "stray")]:
    ran = compile_grammar(bad + "\n")
    assert ran.returncode and why in ran.stderr, (bad, ran)

# num 65; say; ret, with the first line end replaced. By hand, not by assembler.
FIRST, REST = b"meow mEow meoW", b"MeOW\nMeOw\n"
KEPT = [b"\n", b"\r", b"\r\n", b"\n\n", b"\r\r\n", b" \t\n\t "]
REFUSED = [b"\x0b", b"\x0c", b"\x00", b"\x1c", b"\x85", "\x85".encode(), "\xa0".encode(),
           "\u2028".encode(), "\u3000".encode()]
for reader in [[MEOW], *([k] for k in KITCHEN)]:
    for end in KEPT + REFUSED:
        SOURCE.write_bytes(FIRST + end + REST)
        ran = subprocess.run([*reader, SOURCE], capture_output=True, timeout=20)
        if end in KEPT:
            assert (ran.returncode, ran.stdout) == (0, b"65\n"), (reader, end, ran)
        else:
            # The CLI explains on stderr. The kitchen stops before line 1.
            if reader == [MEOW]:
                assert (ran.returncode, ran.stdout) == (1, b"") and b"malformed input at" in ran.stderr, (end, ran)
            else:
                assert (ran.returncode, ran.stdout) == (1, b"!\n@line:0\n"), (end, ran)
for end in [b"\x0b", b"\x0c", "\u2028".encode()]:
    ran = meow(data=b"\n" + FIRST + end + REST)
    assert b"malformed input at 2" in ran.stderr, (end, ran)

# The same byte spelled out inside text is text, and both readers say it.
for reader in [[MEOW], *([k] for k in KITCHEN)]:
    SOURCE.write_bytes(b"meoW meow MEow\nMeOW\nMeOw\n")
    ran = subprocess.run([*reader, SOURCE], capture_output=True, timeout=20)
    assert (ran.returncode, ran.stdout) == (0, b"\x0c\n"), (reader, ran)

# The loader holds 2048 instructions. A full image loads with or without a
# final newline, and one more instruction is refused.
for kitchen in KITCHEN:
    for count, fits in [(2047, True), (2048, True), (2049, False)]:
        for end in [b"", b"\n"]:
            filler = [b"MEOW meow"] * (count - 3)
            SOURCE.write_bytes(b"\n".join([FIRST, b"MeOW", b"MeOw", *filler]) + end)
            ran = subprocess.run([kitchen, SOURCE], capture_output=True, timeout=20)
            want = (0, b"65\n") if fits else (1, b"!\n@line:0\n")
            assert (ran.returncode, ran.stdout) == want, (count, end, ran)

# Swapping two names in a table
# survives every round trip, so these words are written out by hand.
HAND = [
    (b"meoW meow MEow", b'text "\\f"\n'),
    (b"MEOW MEOW meoW mEow", b"yield_value\n"),
    (b"MEOW MEOW meoW mEoW", b"resume_with\n"),
    (b"MEOW MEOW", b"fail\n"),
    (b"MEOW MEOW MeoW", b"ticks\n"),
    (b"MEOW meow", b"add\n"),
    (b"MEOw", b"drop\n"),
]
for words, name in HAND:
    ran = meow("-d", "--workload", data=words + b"\n")
    assert ran.stdout == name, (words, name, ran)
    assert meow("-a", "--workload", data=name).stdout == words + b"\n", name

# Walk the compiled table at random, then home by the shortest way. Everything
# it can spell, short of a duplicate or missing label, must come back unchanged.
lines = header.splitlines()
strings = [line.strip().strip(';').strip('"') for line in lines if line.startswith("    \"")]
kinds_of, accept, *rows = strings
DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-"
arrows = []
for cells in rows:
    steps = []
    for byte, kind in enumerate(kinds_of):
        at = 3 * DIGITS.index(kind)
        goal = 64 * DIGITS.index(cells[at]) + DIGITS.index(cells[at + 1])
        if goal:
            steps.append((byte, goal))
    arrows.append(steps)
home = {s: None for s, yes in enumerate(accept) if yes == "1"}
queue = deque(home)
while queue:
    goal = queue.popleft()
    for s, steps in enumerate(arrows):
        for byte, to in steps:
            if to == goal and s not in home:
                home[s] = (byte, to)
                queue.append(s)
assert len(home) == len(rows) - 1, "a state that can't finish"

LABELS = (b"mEOw", b"mEOW", b"Meow", b"MeoW")  # label, jump, unless, call


def plain(line):  # a number may be written with leading zeros
    words = line.split()
    if words[0] not in (b"meoW", b"MEOW"):
        while len(words) > 2 and words[1] == b"meow":
            del words[1]
    return b" ".join(words)


rng = random.Random(2027)
reached, whole = set(), 0
for _ in range(400):
    state, out = 1, bytearray()
    for _ in range(rng.randrange(400)):
        # Gaps are two bytes of six in most states. Prefer the letters.
        letters = [a for a in arrows[state] if a[0] > 32]
        byte, state = rng.choice(letters if letters and rng.random() < .8 else arrows[state])
        out.append(byte)
        reached.add(state)
    while home[state]:
        byte, state = home[state]
        out.append(byte)
        reached.add(state)
    # Leave out what the grammar doesn't decide: labels, jumps and huge numbers.
    wanted = []
    for line in out.splitlines():
        words = line.split()
        takes_number = words and words[0] not in (b"meoW", b"MEOW")
        if words and words[0] not in LABELS and not (takes_number and len(words) > 16):
            wanted.append(b" ".join(words))
    if not wanted:
        continue
    listing = meow("-d", data=b"\n".join(wanted) + b"\n")
    assert listing.returncode == 0, (wanted, listing)
    again = meow("-a", data=listing.stdout)
    assert again.returncode == 0, (wanted, listing, again)
    got = [w for w in again.stdout.split(b"\n") if w]
    assert got == [plain(w) for w in wanted], (wanted, again)
    whole += len(wanted)
print(f"PASS .meow grammar: {len(KITCHEN) + 1} readers, {whole} random lines round trip, "
      f"{len(reached)} of {len(rows) - 1} states reached")
