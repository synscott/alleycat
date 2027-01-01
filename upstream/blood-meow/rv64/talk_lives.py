"""Random conversations: every word goes to the cat or parent it was meant for.

The root starts cats and gives them turns, with a plain resume or with a value (sys21).
Each cat answers with a value (sys20), yields, finishes or faults. A small model predicts
every line. Both sides keep a marker under the words they exchange and print it after the
turn, so an extra or missing word shows at once. Old handles stay in play.

usage: talk_lives.py HOST_KITCHEN [FAILURE.masm]
"""
import os, subprocess, sys, tempfile
from collections import Counter
from hypothesis import HealthCheck, example, given, settings, strategies as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mail_lives import assemble, number

LIVES, CATS, STEPS = 8, 7, 24    # the root has 8 globals for handles

class Life:
    def __init__(self, start): self.start, self.waits, self.code, self.marker = start, "fresh", [], None

class Talk:
    def __init__(self): self.root, self.want, self.seen, self.lives, self.over = [], [], Counter(), [], False
    def start(self, value):
        if self.over or len(self.lives) == LIVES or sum(l.waits != "gone" for l in self.lives) == CATS: return
        self.root += [f"num {len(self.lives)}", *number(value), "sys2", f"save {len(self.lives)}"]
        self.lives.append(Life(value))
    def turn(self, cat, valued, sent, act, word, mark):
        if self.over or not self.lives: return
        cat %= len(self.lives); life = self.lives[cat]
        self.root += [*number(mark), f"global {cat}", *(number(sent)+["sys21"] if valued else ["resume"]), "say"]
        if life.waits == "gone":
            self.seen["old handle"] += 1; self.root.append("say"); self.want += ["0", str(mark)]; return
        if valued and life.waits == "plain":   # the caller's fault, and the caller is the root
            self.seen["value to a plain yield"] += 1; self.want.append("!"); self.over = True; return
        if not valued and life.waits == "valued":
            self.seen["no value for a waiting cat"] += 1; return self.died(life, mark)
        if life.waits == "fresh":
            life.code += ["say"]*(2 if valued else 1); self.want += [str(sent)]*valued + [str(life.start)]
        else:
            life.code += ["say"]*(2 if life.waits == "valued" else 1)
            self.want += [str(sent)]*(life.waits == "valued") + [str(life.marker)]
        if act == "answer":
            life.marker = word+1; life.code += [*number(word+1), *number(word), "sys20"]
            if not valued: self.seen["answer to a plain resume"] += 1; return self.died(life, mark)
            life.waits = "valued"; self.seen["answered 0" if word == 0 else "answered"] += 1
            self.root += ["say", "say"]; self.want += ["2", str(word), str(mark)]
        elif act == "yield":
            life.marker = word; life.code += [*number(word), "yield"]; life.waits = "plain"
            self.seen["plain yield"] += 1; self.root.append("say"); self.want += ["1", str(mark)]
        elif act == "ret":
            life.code.append("ret"); life.waits = "gone"; self.root.append("say"); self.want += ["0", str(mark)]
        else: life.code += ['text "ow"', "fail"]; self.died(life, mark)
    def died(self, life, mark):
        life.waits = "gone"; self.root += ["drop", "say"]; self.want += ["-1", str(mark)]
    def recipe(self):
        m = self.root + ["ret"]
        for i, l in enumerate(self.lives): m += [f"label {i}", *l.code, "ret"]
        return m

v = st.integers(-3, 3)
step = st.one_of(st.tuples(st.just("start"), v), *[st.tuples(st.just("turn"), st.integers(0, LIVES-1), st.booleans(), v,
       st.sampled_from(["answer", "answer", "yield", "ret", "crash"]), v, v)]*3)
steps = st.lists(st.lists(step)).map(lambda g: [("start", 1)]+sum(g, [])[:STEPS])

def main(kitchen, failure=None):
    seen = Counter()
    @settings(max_examples=int(os.environ.get("TALK_EXAMPLES", 600)), deadline=None, database=None,
              derandomize="TALK_RANDOM" not in os.environ, suppress_health_check=[HealthCheck.too_slow])
    @given(steps)
    @example(steps=[("start", 7), ("turn", 0, True, 42, "answer", 0, 99)])    # an answer of 0 is still an answer
    def every_word_reaches_its_reader(steps):
        t = Talk()
        for name, *a in steps: getattr(t, name)(*a)
        masm = t.recipe()
        with tempfile.NamedTemporaryFile("w", suffix=".meow") as f:
            f.write(assemble(masm)); f.flush()
            ran = subprocess.run([kitchen, f.name], capture_output=True, text=True, timeout=10)
        got = ran.stdout.splitlines()
        want = t.want + [f"@line:{len(t.root)-1}"]*t.over    # the sys21 before a say that never runs
        if ran.returncode != int(t.over) or got != want:
            if failure: open(failure, "w").write("\n".join(masm)+"\n")
            raise AssertionError(f"wanted exit {int(t.over)} {want}\n     got exit {ran.returncode} {got}\nrecipe: "+"; ".join(masm))
        seen.update(t.seen)
    every_word_reaches_its_reader()
    print("PASS talk:", ", ".join(f"{k} {n}" for k, n in sorted(seen.items())))
if __name__ == "__main__": main(os.path.abspath(sys.argv[1]), *sys.argv[2:3])
