"""Random evenings at the curiosity> prompt: what gets typed, and how long between.

Time is an input too. Every step is a number of seconds to wait and a command to type, maybe
many times over, maybe with a typo or a pause halfway through. A model of the shell says what
must be on the screen, byte for byte. Cats and programs are run by a second, smaller kitchen
below, straight from their recipes, so the model knows when each one's 4,096 instructions end.

A failure shrinks to a short evening in words. With FAILURE, its keys, pauses and all, are
saved there and its boot archive beside them: `host_kitchen FAILURE.boot FAILURE` plays it again.

This is 🦋's idea: make the delays part of the input, and shrink both. Lain started it, and
Ari suggested the repeat counts.

usage: shell_lives.py HOST_KITCHEN CURIOSITY.masm CURIOSITY.meow [FAILURE]
"""
import os, shutil, subprocess, sys, tempfile
from collections import Counter
from hypothesis import HealthCheck, example, given, settings, strategies as st
here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..", "tools")]

LIFE, STACK, FRAMES, KEPT, JOBS = 4096, 32, 8, 8, 3
CATS = ["mochi", "tofu", "miso"]
LAST = "curiosity> "
ENOUGH = 60_000    # keys: host_kitchen takes 65,536, and the last step and `quit` have to fit
SHARED = 960_000   # of the prompt's 1,000,000 instructions between real waits

def recipe(text):
    """[(line in the .meow, instruction, operand)]. Whole-line comments have no line there."""
    rows = [row.strip() for row in text.splitlines()]
    rows = [row for row in rows if not row.startswith("#")]
    return [(n, *(row.split(None, 1)+[""])[:2]) for n, row in enumerate(rows, 1) if row]

class Worker:
    """An isolated worker, for the few instructions that cats and the test programs use."""
    def __init__(self, code, start, value, where=""):
        self.where, self.code, self.fuel, self.stack, self.frames = where, code, LIFE, [value], [[None, {}]]
        self.labels = {arg: pc for pc, (_, op, arg) in enumerate(code) if op == "label"}
        self.pc = self.labels[start] if start else 0
    def turn(self, note=None):
        """-> (text printed, None when she yields, True when she's done, or how she fell over)"""
        said, s = [], self.stack
        while True:
            line, op, arg = self.code[self.pc]
            def fell(why): return "".join(said), f"{self.where}line {line} ({op}): {why}"
            if not self.fuel: return fell("worker out of fuel")
            self.fuel -= 1; self.pc += 1
            slots = self.frames[-1][1]
            if op in ("num", "load", "text", "take"):
                if len(s) == STACK: return fell("stack full")
                if op == "num": s.append(int(arg))
                elif op == "text": s.append(arg.strip('"'))
                elif op == "load": s.append(slots[arg])
                else: s += [0] if note is None else [note, 1]; note = None
            elif op == "yield": return "".join(said), None
            elif op == "jump": self.pc = self.labels[arg]
            elif op == "call":
                if len(self.frames) == FRAMES: return fell("call stack full")
                self.frames.append([self.pc, {}]); self.pc = self.labels[arg]
            elif op == "ret":
                back, _ = self.frames.pop()
                if back is None: return "".join(said), True
                self.pc = back
            elif op == "label": pass
            elif op not in ("store", "say", "drop", "unless", "eq", "add"):
                raise NotImplementedError(f"this small kitchen can't run {op}")
            else:
                if len(s) < (2 if op in ("eq", "add") else 1): return fell("pop from empty list")
                top = s.pop()
                if op == "store": slots[arg] = top
                elif op == "say": said.append(f"{top}\n")
                elif op == "unless": self.pc = self.pc if top else self.labels[arg]
                elif op == "eq": s.append(int(s.pop() == top))
                elif op == "add": s.append(s.pop()+top)

class Cat:
    def __init__(self, name, number): self.name, self.number, self.naps, self.life = name, number, 0, None

class Shell:
    def __init__(self, shell, programs):
        self.shell, self.programs = shell, programs
        self.cats = [Cat(name, n) for n, name in enumerate(CATS, 1)]
        self.jobs, self.last, self.reports = [None]*JOBS, 0, []
        self.seconds = self.lives = self.faults = self.spent = self.breaths = 0
        self.keys, self.screen, self.seen, self.over = bytearray(), ["the kitchen is warm. type help\n"+LAST], Counter(), False

    def put(self, *texts): self.screen += texts
    def fell(self, name, how):
        self.faults += 1; self.seen["crash report"] += 1
        self.seen["old report let go"] += len(self.reports) == KEPT
        self.reports = (self.reports+[(self.faults, name, how)])[-KEPT:]
        self.put(f"{name} crashed! {how}\neveryone else is fine. crash report {self.faults}\n")
    def wake(self, cat):
        self.lives += 1; cat.life = Worker(self.shell, "90", cat.number)
        assert cat.life.turn() == ("", None)
    def cat_turn(self, cat, note=None):
        _, how = cat.life.turn(note)
        if how is None: return True
        if note == 1: cat.life = None; self.fell(cat.name, how)
        else: self.faults += 1; self.wake(cat)   # worn out: nobody's crash
        return False

    def second(self, line_empty):
        self.seconds += 1; self.spent = 0
        for cat in reversed(self.cats):
            if cat.life:
                cat.naps += 1
                if not self.cat_turn(cat): self.seen["worn out in a nap"] += 1
        if not line_empty or not any(self.jobs):
            self.seen["jobs wait for the line"] += any(self.jobs); return
        for slot in reversed(range(JOBS)):
            if not self.jobs[slot]: continue
            number, name, life = self.jobs[slot]
            text, how = life.turn()
            self.put("\r           \r", text)
            if how is None: continue
            self.jobs[slot] = None
            if how is True: self.put(f"job {number}, {name} is done\n"); self.seen["job done"] += 1
            else: self.fell(name, how); self.seen["job crashed"] += 1
        self.put(LAST)
    def wait(self, seconds, line_empty=True):
        self.keys += b"\0"*seconds
        for _ in range(seconds): self.second(line_empty)

    def type(self, command, pause=None, slip=None):
        """pause=(letter, seconds), slip=letter for a typo: where in the line it happens."""
        # A key costs the prompt about 120 instructions, and a command up to 2,000. 600 pats fit.
        cost = 120*(len(command)+1)+(330 if command.startswith("pet") else 90_000 if command == "run nap" else 2_000)
        if self.spent+cost > SHARED: self.wait(1); self.breaths += 1
        self.spent += cost
        for n, letter in enumerate(command):
            if pause and n == pause[0] % len(command): self.wait(pause[1], n == 0)
            if slip is not None and n == slip % len(command):
                self.keys += b"x\x7f"; self.put("x\b \b"); self.spent += 250
            self.keys += letter.encode(); self.put(letter)
        self.keys += b"\n"; self.put("\n")
        words = command.split(" "); verb, name = words[0], words[1] if len(words) > 1 else None
        self.seen[verb] += 1
        getattr(self, "do_"+verb)(name) if name else getattr(self, "do_"+verb)()
        if not self.over: self.put(LAST)

    def do_uptime(self): self.put(f"up {self.seconds} seconds\n")
    def do_cats(self):
        for cat in reversed(self.cats):
            self.put(cat.name+(f" is awake, naps {cat.naps}\n" if cat.life else " is asleep\n"))
    def do_report(self):
        for number, name, how in self.reports: self.put(f"{number} {name}: {how}\n")
        if not self.reports: self.put("no crashes yet\n")
    def do_ls(self): self.put("shell\n", *(f"{name}\n" for name in self.programs))
    def do_ps(self):
        self.put(*(f"{cat.name} is napping\n" for cat in reversed(self.cats) if cat.life))
        self.put(*(f"job {job[0]}, {job[1]}\n" for job in reversed(self.jobs) if job))
    def do_start(self, name):
        cat = self.cats[CATS.index(name)]
        if cat.life: self.put("already awake\n"); return
        self.wake(cat); self.put(f"{name} wakes up. lives so far: {self.lives}\n")
    def do_pet(self, name):
        cat = self.cats[CATS.index(name)]
        if not cat.life: self.put("fast asleep. start it first\n")
        elif self.cat_turn(cat, 2): self.put(f"{name}: prrr\n")
        else:
            self.seen["worn out by a pat"] += 1
            self.put(f"{name} was worn out, and has just woken up again. pet her now\n")
    def do_crash(self, name):
        cat = self.cats[CATS.index(name)]
        if not cat.life: self.put("fast asleep. start it first\n")
        else: self.cat_turn(cat, 1)
    def do_run(self, name):
        life = Worker(self.programs[name], None, 0, name+":")
        while True:
            text, how = life.turn(); self.put(text)
            if how is not None: break
        if how is not True: self.fell(name, how)
    def do_spawn(self, name):
        if all(self.jobs): self.seen["no room"] += 1; self.put("three jobs is all i can watch\n"); return
        slot = max(n for n, job in enumerate(self.jobs) if not job)
        self.last += 1; self.jobs[slot] = (self.last, name, Worker(self.programs[name], None, 0, name+":"))
        self.put(f"job {self.last}, {name}\n")
    def do_kill(self, number):
        for slot, job in enumerate(self.jobs):
            if job and job[0] == int(number):
                self.seen["job stopped"] += 1; self.jobs[slot] = None
                self.put(f"job {number}, {job[1]} stopped\n"); return
        self.put("no such job. try ps\n")
    def do_quit(self): self.put("goodnight!\n"); self.over = True

# A step: seconds to wait, a command, how many times, where to pause or slip while typing it.
# Mostly short, sometimes right at the end of a cat's life: she has 1,023 naps in her, or 585
# pats. The long waits also take the clock round its circle, every 107 seconds.
def mostly(usual, *rare): return st.integers(0, 7).flatmap(lambda n: rare[7-n] if n > 7-len(rare) else usual)
seconds = mostly(st.integers(0, 3), st.integers(1015, 1026), st.integers(0, 300))
times = mostly(st.just(1), st.integers(1, 5), st.integers(578, 590))
programs = ["hello", "counter", "crash", "nap"]
command = st.one_of(
    st.builds("{} {}".format, st.sampled_from(["start", "start", "pet", "crash"]), st.sampled_from(CATS)),
    st.builds("{} {}".format, st.sampled_from(["run", "spawn", "spawn"]), st.sampled_from(programs+["nap"])),
    st.sampled_from(["cats", "report", "uptime", "ps", "ls", "kill", "kill", "kill"]))
step = st.tuples(seconds, command, times, mostly(st.none(), st.tuples(st.integers(0, 12), st.integers(1, 3))),
                 mostly(st.none(), st.integers(0, 12)))

# Someone is usually up when the evening starts.
evenings = st.builds(lambda up, rest: [(0, f"start {cat}", 1, None, None) for cat in up]+rest,
                     st.lists(st.sampled_from(CATS), unique=True), st.lists(step, max_size=25))

# Random evenings needn't hit every edge, so one always does.
EVERYTHING = [(wait, command, times, pause, None) for wait, command, times, pause in (
    (0, "start mochi", 1, None), (0, "pet mochi", 585, None),    # worn out by the last pat
    (0, "spawn hello", 1, None), (0, "spawn crash", 1, None), (0, "spawn nap", 2, None),    # no room for the last
    (1, "uptime", 1, (2, 1)), (3, "kill", 1, None),    # jobs crash, wait for the line, finish, and are stopped
    (0, "run crash", 9, None), (1023, "pet mochi", 1, None))]    # one report let go, and worn out in a nap
RARE = ["worn out by a pat", "worn out in a nap", "jobs wait for the line", "job done", "job crashed",
        "job stopped", "no room", "old report let go"]

FULL = ", and the keyboard is full"

def evening(shell, library, steps):
    """-> the model at the end, and what happened in words"""
    model, words = Shell(shell, library), []
    for wait, command, times, pause, slip in steps:
        model.wait(wait)
        if len(model.keys) >= ENOUGH: words.append(f"  wait {wait} s{FULL}"); break
        # A bare kill means the oldest job there is, or else one that isn't there.
        if command == "kill": command = f"kill {min((job[0] for job in model.jobs if job), default=model.last+1)}"
        before, typed = model.breaths, 0
        while typed < times and len(model.keys) < ENOUGH:
            model.type(command, *((None, None) if typed else (pause, slip))); typed += 1
        line = (f"wait {wait} s, " if wait else "")+command+(f" x{typed}" if typed > 1 else "")
        if pause: line += f", pausing {pause[1]} s before letter {pause[0] % len(command)+1}"
        if slip is not None: line += f", with a typo at letter {slip % len(command)+1}"
        # Too much typing with no pause at all ends the shell, and that's documented.
        if model.breaths > before: line += f", and {model.breaths-before} s to let the shell catch up"
        if len(model.keys) >= ENOUGH: words.append("  "+line+FULL); break
        words.append("  "+line)
    for command in ("cats", "ps", "report", "uptime", "quit"): model.type(command)
    return model, "\n".join(words)

def main(kitchen, masm, meow, failure=None):
    from mail_lives import assemble
    shell = recipe(open(masm).read())
    sources = {name: open(f"tests/archive/{name}.masm").read() for name in programs[:3]}
    sources["nap"] = "label 1\nyield\njump 1\n"   # a job that only ends by wearing out
    library = {name: recipe(text) for name, text in sources.items()}
    seen = Counter()
    with tempfile.TemporaryDirectory() as work:
        boot, keys = os.path.join(work, "boot"), os.path.join(work, "keys")
        for name, text in sources.items():
            with open(os.path.join(work, name), "w") as f:
                f.write(assemble([row for row in text.splitlines() if row and not row.startswith("#")]))
        subprocess.run([sys.executable, os.path.join(here, "..", "tools", "pack_archive.py"), boot, f"shell={meow}",
                        *(f"{name}={os.path.join(work, name)}" for name in sources)], check=True, stdout=subprocess.DEVNULL)
        edges = evening(shell, library, EVERYTHING)[0].seen
        assert all(edges[name] for name in RARE), edges
        @settings(max_examples=int(os.environ.get("SHELL_EXAMPLES", 120)), deadline=None, database=None,
                  derandomize="SHELL_RANDOM" not in os.environ,
                  suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
        @given(evenings)
        @example(EVERYTHING)
        @example([(0, "start mochi", 1, None, None), (0, "pet mochi", 584, None, None), (3, "pet mochi", 16, None, None)])
        # Six instructions left for a pat that costs seven. One more in her life, and she'd purr.
        @example([(0, "start mochi", 1, None, None), (0, "pet mochi", 582, None, None), (3, "pet mochi", 1, None, None)])
        # More typing than the keyboard holds.
        @example([(0, "spawn counter", 590, None, None)]*8)
        # Nobody types for 100 minutes: fifteen lives wear out, and no old record may be left over.
        @example([*((0, f"start {cat}", 1, None, None) for cat in CATS), (6000, "pet mochi", 1, None, None)])
        def the_screen_says_what_the_model_says(steps):
            model, words = evening(shell, library, steps)
            with open(keys, "wb") as f: f.write(model.keys)
            try:
                ran = subprocess.run([kitchen, boot, keys], capture_output=True, timeout=20)
                status, got = ran.returncode, ran.stdout
            except subprocess.TimeoutExpired as late: status, got = "never", late.stdout or b""
            want, got = "".join(model.screen), got.decode(errors="replace")
            if got != want or status:
                if failure: shutil.copy(keys, failure); shutil.copy(boot, failure+".boot")
                at = next((n for n, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
                raise AssertionError(f"exit {status}, and the screen goes wrong after {got[max(0, at-120):at]!r}\n"
                                     f"wanted {want[at:at+120]!r}\n   got {got[at:at+120]!r}\nthe evening:\n{words}")
            seen.update(model.seen)
        the_screen_says_what_the_model_says()
    print("PASS shell lives: random evenings match the model on the host kitchen;", ", ".join(f"{name} {seen[name]}" for name in RARE))

if __name__ == "__main__": main(os.path.abspath(sys.argv[1]), *sys.argv[2:])
