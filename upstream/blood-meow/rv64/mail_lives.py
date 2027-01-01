"""Random lives, random letters: nobody may read another life's mail.

Hypothesis writes the steps. Each one starts a cat, posts a letter or gives a
cat one turn, and a small model predicts every line the recipe should print.
The root grants a new cat a send right at index 1 to her friend, and grants
itself index 1 before each of its own posts. Endpoints stay in the pool after
their cat is gone, so old addresses keep getting new letters. A failure
shrinks to the shortest recipe that shows it, which is saved as MASM for the
other backends.

The steps are a plain list, not a RuleBasedStateMachine: a list shrinks to two
or three steps, and the state machine kept five cats nobody needed.

usage: mail_lives.py HOST_KITCHEN [FAILURE.masm]
"""
import json, os, subprocess, sys, tempfile
from collections import Counter
from hypothesis import HealthCheck, given, settings, strategies as st

NAMES = """num text load store global save label jump unless call ret say show dup
drop add sub eq vector map get put delete append shift remove size fiber resume
yield fail""".split()
CATS = 7        # worker slots
LIVES = 12      # a crash keeps one of 16 records, and the address book holds 16
STEPS = 30      # at most 14 instructions each, and a recipe holds 1024

def nibble(n):
    return "".join("meow"[i].upper() if n >> 3-i & 1 else "meow"[i] for i in range(4))

def assemble(masm):
    """The part of `meow -a` these recipes use."""
    out = []
    for row in masm:
        name, _, operand = row.partition(" ")
        if name.startswith("sys"):
            n = int(name[3:])
            words = [15, 15] + ([n >> 4, n & 15] if n > 15 else [n])
        else:
            n = NAMES.index(name)
            words = [n] if n < 15 else [15, n-15]
            if name == "text":
                words += [d for b in json.loads(operand).encode() for d in (b >> 4, b & 15)]
            elif n < 10:
                words += [int(d, 16) for d in f"{int(operand):x}"]
        out.append(" ".join(map(nibble, words)))
    return "\n".join(out) + "\n"

def number(n):
    return [f"num {n}"] if n >= 0 else ["num 0", f"num {-n}", "sub"]

class Life:
    def __init__(self, slot, friend):
        self.slot, self.friend, self.mail, self.code = slot, friend, None, ["store 0"]

class Kitchen:
    """The model, and the recipe written alongside it."""
    def __init__(self):
        # Global 0 is the address book. Globals 1-7 hold each slot's latest cat.
        self.root, self.want, self.seen = ["vector", "save 0"], [], Counter()
        self.lives, self.home = [], {}

    def deliver(self, to, value):
        life = self.lives[to]
        fresh = self.home.get(life.slot) is life
        ok = fresh and life.mail is None
        if ok: life.mail = value
        self.seen["delivered" if ok else "mailbox full" if fresh else
                  "old address, slot reused" if life.slot in self.home else
                  "old address, slot empty"] += 1
        return str(int(ok))

    def start(self, friend):
        """A cat is born with at most one send right, perhaps to an old address."""
        if len(self.lives) == LIVES or len(self.home) == CATS: return
        friend = None if friend is None or not self.lives else friend % len(self.lives)
        slot = min(set(range(1, CATS+1)) - set(self.home))
        self.root += [f"num {len(self.lives)}", "num 0"]
        self.root += ["sys2", f"save {slot}", "global 0", f"global {slot}", "sys18", "append"]
        if friend is not None:
            self.root += [f"global {slot}", "num 1", "global 0", f"num {friend}", "get", "sys19"]
        self.home[slot] = Life(slot, friend)
        self.lives.append(self.home[slot])

    def post(self, to, value):
        if not self.lives: return
        to %= len(self.lives)
        self.root += ["num 0", "num 1", "global 0", f"num {to}", "get", "sys19"]
        self.root += ["num 1", *number(value), "sys16", "say"]
        self.want.append(self.deliver(to, value))

    def turn(self, cat, act, value):
        """Resume one cat. She does one thing, then yields, finishes or faults."""
        if not self.home: return
        life = self.home[sorted(self.home)[cat % len(self.home)]]
        self.root += [f"global {life.slot}", "resume", "say"]
        if act == "take":
            life.code += ["sys17", "say"]
            if life.mail is None: self.want.append("0")
            else:
                life.code.append("say")
                self.want += ["1", str(life.mail)]
                self.seen["letter read"] += 1
            life.mail = None
        elif act == "post" and life.friend is None:
            # No right, so the post faults. An earlier cat's right must not answer.
            life.code += ["num 1", *number(value), "sys16", "say"]
            self.seen["posted without a right"] += 1
            act = "fault"
        elif act == "post":
            life.code += ["num 1", *number(value), "sys16", "say"]
            self.want.append(self.deliver(life.friend, value))
        if act in ("take", "post"):
            life.code.append("yield")
            self.want.append("1")
            return
        if life.mail is not None: self.seen["died with mail unread"] += 1
        del self.home[life.slot]
        if act != "fault": life.code += ["ret"] if act == "ret" else ['text "ow"', "fail"]
        self.want.append("0" if act == "ret" else "-1")
        if act != "ret": self.root.append("drop") # her diagnostic

    def recipe(self):
        masm = self.root + ["ret"]
        for i, life in enumerate(self.lives):
            masm += [f"label {i}", *life.code]
            if life.code[-1] not in ("ret", "fail"): masm.append("ret")
        return masm

index, value = st.integers(0, LIVES-1), st.integers(-99, 99)
step = st.one_of(
    st.tuples(st.just("start"), st.none() | index),
    st.tuples(st.just("post"), index, value),
    st.tuples(st.just("turn"), index, st.sampled_from(["take", "post", "crash", "ret"]), value))
# A list averages five entries, too short for a slot to be reused. A list of lists isn't.
steps = st.lists(st.lists(step)).map(lambda groups: sum(groups, [])[:STEPS])

def main(kitchen, failure=None):
    seen = Counter()

    @settings(max_examples=int(os.environ.get("MAIL_EXAMPLES", 600)), deadline=None,
              database=None, derandomize="MAIL_RANDOM" not in os.environ,
              suppress_health_check=[HealthCheck.too_slow])
    @given(steps)
    def nobody_reads_another_lifes_mail(steps):
        model = Kitchen()
        for name, *args in steps: getattr(model, name)(*args)
        masm = model.recipe()
        with tempfile.NamedTemporaryFile("w", suffix=".meow") as f:
            f.write(assemble(masm))
            f.flush()
            run = subprocess.run([kitchen, f.name], capture_output=True, text=True, timeout=10)
        if run.returncode or run.stdout.splitlines() != model.want:
            if failure: # Hypothesis replays the shortest one last
                with open(failure, "w") as f: f.write("\n".join(masm) + "\n")
            raise AssertionError(f"wanted {model.want}\n     got {run.stdout.splitlines()}\nrecipe: " + "; ".join(masm))
        seen.update(model.seen)

    nobody_reads_another_lifes_mail()
    # A test that never reuses a slot would pass whatever the runtime did.
    rare = {k: seen[k] for k in ("delivered", "mailbox full", "old address, slot reused",
            "old address, slot empty", "letter read", "died with mail unread", "posted without a right") if seen[k] < 50}
    assert not rare, f"hardly tried: {rare}"
    print("PASS mail:", ", ".join(f"{k} {n}" for k, n in sorted(seen.items())))

if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), *sys.argv[2:3])
