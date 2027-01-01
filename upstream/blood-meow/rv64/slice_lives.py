"""Random interruptions: a cat cut off anywhere still says exactly the same thing.

Hypothesis writes programs for two cats. The root gives them turns in rotation until both
are done, answering each `sys20` with its word plus one. The same recipe runs three times:
with no slices, with a slice of 1 for both, and with a random slice for each cat (sys37).
A cut lands before every instruction in turn, and the other cat runs in between. What each
cat prints, how her turns end, her diagnostic and the word under it must match the uncut
run byte for byte. A cat who never stops must still run out of fuel at the same line.

The uncut run is the model, so a fault that is the same with and without slices is not
seen here; talk_lives.py and buffer_lives.py check those against Python.

usage: slice_lives.py HOST_KITCHEN [FAILURE.masm]
"""
import os, subprocess, sys, tempfile
from collections import Counter
from hypothesis import HealthCheck, example, given, settings, strategies as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mail_lives import assemble, number

FUEL, STEPS = 4096, 16

class Cat:
    """Writes one cat's code. Locals: 0-3 integers, 5 scratch, 6 a vector, 7 a buffer."""
    def __init__(self, me, valued, steps, end):
        self.label, self.depth, self.kept = 100*(me+1), 1+valued, set()
        self.first = self.valued = valued     # does her first turn bring a word?
        self.letters, self.items, self.seen = 1, 0, Counter()
        self.code = [f"label {self.label}", "vector", "store 6", "num 8", "sys40", "store 7"]
        self.twice = self.fresh()
        for name, a, b in steps: getattr(self, name)(a, b)
        self.code += ["say"]*self.depth       # a lost or extra word shows here
        for k in range(8): self.code += ["load 7", f"num {k}", "get", "say"]
        for k in range(self.items): self.code += ["load 6", f"num {k}", "get", "say"]
        self.code += ["load 6", "size", "say"]
        self.seen[end] += 1
        if end == "ret": self.code.append("ret")
        elif end == "crash": self.code += ['text "ow"', "fail"]
        else: spin = self.fresh(); self.code += [f"label {spin}", f"jump {spin}"]
        self.code += [f"label {self.twice}", "store 0", "load 0", "load 0", "add", "ret"]
    def fresh(self): self.label += 1; return self.label
    def push(self, a, b): self.code += number(a); self.depth += 1
    def need(self, n):
        while self.depth < n: self.push(self.depth, 0)
    def say(self, a, b): self.need(1); self.code.append("say"); self.depth -= 1
    def show(self, a, b): self.need(1); self.code.append("show"); self.depth -= 1
    def dup(self, a, b): self.need(1); self.code.append("dup"); self.depth += 1
    def sub(self, a, b): self.need(2); self.code.append("sub"); self.depth -= 1
    def keep(self, a, b):
        self.need(1); self.code.append(f"store {a%4}"); self.kept.add(a%4); self.depth -= 1
    def recall(self, a, b):
        if a%4 not in self.kept: self.keep(a, b)
        self.code.append(f"load {a%4}"); self.depth += 1
    def call(self, a, b): self.need(1); self.code.append(f"call {self.twice}"); self.seen["call"] += 1
    def item(self, a, b):
        self.code += ["load 6", *number(b), "append", "load 6", f"num {a%(self.items+1)}", "get"]
        self.items += 1; self.depth += 1; self.seen["item"] += 1
    def byte(self, a, b):
        self.code += ["load 7", f"num {a}", f"num {b+4}", "put"]; self.seen["byte"] += 1   # never 0
    def take(self, a, b):
        self.code.append("sys17"); self.depth += 1+self.letters; self.letters = 0; self.seen["mail"] += 1
    def count(self, a, b):
        again, out = self.fresh(), self.fresh()
        self.code += [f"num {a}", f"label {again}", "dup", f"unless {out}", "dup", "say", "num 1", "sub",
                      f"jump {again}", f"label {out}", "drop"]; self.seen["loop"] += 1
    def rest(self, a, b): self.code.append("yield"); self.valued = False; self.seen["yield"] += 1
    def answer(self, a, b):                   # to a plain resume this is a fault: one time in eight
        if not self.valued and a: return self.rest(a, b)
        self.need(1); self.code.append("sys20"); self.seen["answer" if self.valued else "answer to a plain resume"] += 1

def recipe(cats, slices):
    """Globals: 0-1 handles, 2-3 what each waits for (0 gone, 1 a resume, 2 a word),
    4-5 the word to send, 6 the last status, 7 whether anyone had a turn this round."""
    m = ["num 777"]
    for i, c in enumerate(cats):
        m += [*number(i+5), f"num {100*(i+1)}", "sub", f"num {100*(i+1)}", "add", f"save {i+4}"]
        m += [f"num {100*(i+1)}", *number(i-3), "sys2", f"save {i}", f"num {1+c.first}", f"save {i+2}"]
        m += ["num 0", "num 1", f"global {i}", "sys18", "sys19", "num 1", f"num {40+i}", "sys16", "drop"]
    m += ["label 1", "num 0", "save 7"]
    for i in range(len(cats)):
        plain, got, over, one, zero, done = (10*(i+1)+k for k in range(6))
        m += [f"global {i+2}", f"unless {done}", "num 1", "save 7", f'text "\\u0001{i}"', "show",
              f"num {slices[i]}", "sys37", f"num {60+i}", f"global {i}",
              f"global {i+2}", "num 2", "eq", f"unless {plain}", f"global {i+4}", "sys21", f"jump {got}",
              f"label {plain}", "resume", f"label {got}", "save 6",
              "global 6", "num 3", "eq", f"unless {over}", "num 1", f"save {i+2}", "drop", f"jump {done}",
              f"label {over}", "global 6", "say", "global 6", f"save {i+2}",
              "global 6", "num 2", "eq", f"unless {one}", "dup", "num 1", "add", f"save {i+4}", "say",
              f"label {one}", "global 6", "num 1", "add", f"unless {zero}", "say", f"jump {done}",
              f"label {zero}", "num 0", f"save {i+2}", "say", "say", f"label {done}"]
    m += ["global 7", "unless 2", "jump 1", "label 2", 'text "\\u0001r"', "show", "say", "ret"]
    return m + [row for c in cats for row in c.code]

def run(kitchen, masm):
    """Each cat's bytes, joined across her turns, and how many turns she had."""
    with tempfile.NamedTemporaryFile("w", suffix=".meow") as f:
        f.write(assemble(masm)); f.flush()
        ran = subprocess.run([kitchen, f.name], capture_output=True, text=True, timeout=20)
    heard, turns = {}, Counter()
    for part in ran.stdout.split("\x01")[1:]:
        heard[part[0]] = heard.get(part[0], "")+part[1:]; turns[part[0]] += 1
    return ran.returncode, heard, turns

NAMES = "push say show dup sub keep recall call item byte take count rest answer answer".split()
EVERY = [(name, k%4, 2) for k, name in enumerate(NAMES[:-1]) if name not in ("rest", "answer")]
step = st.tuples(st.sampled_from(NAMES), st.integers(0, 7), st.integers(-3, 3))
cat = st.tuples(st.booleans(), st.lists(step, max_size=STEPS), st.sampled_from(["ret", "ret", "crash", "spin"]))

def main(kitchen, failure=None):
    seen = Counter()
    @settings(max_examples=int(os.environ.get("SLICE_EXAMPLES", 600)), deadline=None, database=None,
              derandomize="SLICE_RANDOM" not in os.environ, suppress_health_check=[HealthCheck.too_slow])
    @given(st.tuples(cat, cat), st.tuples(st.integers(1, 12), st.integers(1, 12)))
    @example(cats=((True, [("byte", 0, 2), *EVERY, ("answer", 0, 0), ("rest", 0, 0)], "ret"),
                   (False, [("byte", 0, 2), *EVERY, ("rest", 0, 0)], "crash")), slices=(7, 5))
    @example(cats=((True, [("answer", 0, 0)], "ret"), (False, [], "spin")), slices=(2, 3))
    def a_cut_changes_nothing_she_says(cats, slices):
        written = [Cat(i, *c) for i, c in enumerate(cats)]
        code, calm, _ = run(kitchen, recipe(written, (0, 0)))
        assert code == 0 and calm.get("r") == "777\n", f"the uncut run must finish: {code} {calm}"
        for cut in ((1, 1), slices):
            masm = recipe(written, cut)
            code, heard, turns = run(kitchen, masm)
            wrong = code != 0 or heard != calm
            for i in range(2):                # the slices have to bite, or this tests nothing
                if "out of fuel" in calm[str(i)]: wrong |= turns[str(i)] < FUEL//cut[i]
            if wrong:
                if failure: open(failure, "w").write("\n".join(masm)+"\n")
                raise AssertionError(f"slices {cut}\n  uncut {calm}\n    cut {heard} exit {code} turns {dict(turns)}\n"
                                     "recipe: "+"; ".join(masm))
            seen["turns"] += sum(turns.values())
        for c in written: seen.update(c.seen)
        seen["out of fuel"] += sum("out of fuel" in s for s in calm.values())
        seen["other faults"] += sum("): " in s and "out of fuel" not in s for s in calm.values())
    a_cut_changes_nothing_she_says()
    print("PASS slices:", ", ".join(f"{k} {n}" for k, n in sorted(seen.items())))
if __name__ == "__main__": main(os.path.abspath(sys.argv[1]), *sys.argv[2:3])
