"""Compare each isolated worker's byte buffers with fresh Python bytearrays.

Usage: buffer_lives.py HOST_KITCHEN [FAILURE.masm]
Set BUFFER_RANDOM=1 to explore new histories or BUFFER_EXAMPLES to change the count.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from hypothesis import example, given, settings, strategies as st
from mail_lives import assemble, number


sizes = st.one_of(st.sampled_from([1, 2, 511, 512, 513, 1024]), st.integers(1, 1024))


@st.composite
def life(draw):
    lengths = draw(st.lists(sizes, min_size=1, max_size=4))
    actions = []
    for _ in range(draw(st.integers(0, 8))):
        slot = draw(st.integers(0, len(lengths) - 1))
        n = lengths[slot]
        index = draw(st.integers(-n, n - 1))
        value = draw(st.one_of(st.none(), st.integers(0, 255)))
        actions.append((slot, index, value))
    return lengths, actions, draw(st.sampled_from(["return", "fault", "kill"]))


def recipe(history):
    # Occupy six slots so a fresh slot can't hide a missing release.
    root = ["num 0", "num 0", "fiber", "drop"] * 6
    root += ["num 1", "sys40", "store 1", "load 1", "num 0", "num 77", "put"]
    workers = ["label 0", "ret"]
    want = []
    for label, (lengths, actions, end) in enumerate(history, 1):
        root += [f"num {label}", "num 0", "sys2", "store 0", "load 0", "resume", "say"]
        workers += [f"label {label}", "drop"]
        buffers = [bytearray(n) for n in lengths]
        for slot, buf in enumerate(buffers):
            workers += [f"num {len(buf)}", "sys40", f"store {slot}", f"load {slot}", "size", "say"]
            want.append(len(buf))

        # Read first and last before any write. Read back every put, and
        # dirty every last byte before death, even for a one-byte buffer.
        reads = [(i, k, None) for i in range(len(buffers)) for k in (0, -1)]
        dirty = [(i, -1, 255-i) for i in range(len(buffers))]
        for slot, index, value in reads + actions + dirty + reads:
            buf = buffers[slot]
            address = [f"load {slot}", *number(index)]
            if value is not None:
                workers += address + [f"num {value}", "put"]
                buf[index] = value
            workers += address + ["get", "say"]
            want.append(buf[index])

        if end == "kill":
            workers += ["yield", "ret"]
            root += ["load 0", "sys36", "say"]
            want += [1, 1]
        elif end == "fault":
            workers += ["drop"]  # empty stack: consume the diagnostic after -1
            root += ["drop"]
            want.append(-1)
        else:
            workers += ["ret"]
            want.append(0)
        root += ["load 1", "num 0", "get", "say"]
        want.append(77)

    return root + ["ret"] + workers, "".join(f"{v}\n" for v in want).encode()


def shrink_grow(end):
    return [([n] * 4, [], end) for n in (1024, 1, 1024)]


def main(kitchen, failure=None):
    count = int(os.environ.get("BUFFER_EXAMPLES", 600))

    @settings(max_examples=count, deadline=None, report_multiple_bugs=False,
              database=None, derandomize="BUFFER_RANDOM" not in os.environ)
    @given(history=st.lists(life(), min_size=2, max_size=6))
    @example(history=shrink_grow("return"))
    @example(history=shrink_grow("fault"))
    @example(history=shrink_grow("kill"))
    def fresh_buffers(history):
        masm, expected = recipe(history)
        with tempfile.NamedTemporaryFile("w", suffix=".meow") as f:
            f.write(assemble(masm))
            f.flush()
            ran = subprocess.run([kitchen, f.name], capture_output=True, timeout=10)
        if ran.returncode != 0 or ran.stdout != expected:
            if failure:
                Path(failure).write_text("\n".join(masm) + "\n")
            raise AssertionError(f"wanted exit 0 {expected!r}\n"
                                 f"got exit {ran.returncode} {ran.stdout!r} {ran.stderr!r}")

    fresh_buffers()
    print(f"PASS buffer lives: {count} histories + 3 pinned; fresh after return, fault and kill; root unchanged")


if __name__ == "__main__":
    main(*sys.argv[1:])
