# Blood Meow reference

[Back to the quickstart](README.md)

## First boot

Install Blood 0.0.29 (with its std-store) and Clang on PATH. On Linux:

```sh
./build.sh
./meow MEOW/julia.meow
./meow -d MEOW/julia.meow
./meow -a probes/wait.masm > wait.meow
./meow trace MEOW/julia.meow wait.meow > julia.jsonl
./meow stats MEOW/julia.meow wait.meow
./meow bpf probes/resume.meow > resume.bpf
./test.sh  # also needs Python 3 for assertions, not for the VM
```

Uppercase letters set bits (M=8, E=4, O=2, W=1). Each word is a nibble.
System calls start `MEOW MEOW`: one more nibble names `sys0` to `sys15`,
and two more name `sys16` to `sys255`, high nibble first and never zero.
The first four-word calls are the RV64 mailbox calls below. Every tool refuses
a call it doesn't know.

The format is written down once, in [parser/meow.grammar](parser/meow.grammar).
`parser/grammar.awk` compiles it into a table, and both the Blood reader and the
RV64 loader walk that table. The page in `tools/door` still has its own reader,
checked against the Blood one. Words are separated by spaces or tabs, and lines
end with LF, CR or CR LF. Any other byte is refused. After changing the grammar,
remake the checked-in C table (`tests/grammar.py` fails until you do):

```sh
awk -v lang=c -f parser/grammar.awk parser/meow.grammar > rv64/grammar.h
```

Use the .masm listings to follow the instructions. The VM implements the 31
base instructions with signed 64-bit numbers, shared collections and cooperative
fibers. It is for trusted programs: the million-instruction limit is not a memory
or wall-time sandbox. Printing, comparing and searching also spend a separate work
limit, so one instruction can't walk a nested value forever. Deeply nested values and formatting can differ from Python.

## Naming system calls

Use `yield_value` to send a value to the parent and wait; use `resume_with`
to resume a child with a value. The [memories child](MEOW/memories.masm)
and [its parent](MEOW/grants-root.masm) use these names and `give`
(`sys41`) to transfer a file. The cartridges are identical with either spelling.

The [syscall table](parser/syscalls.tsv) is the vocabulary for both assembly
and named disassembly. Each row gives a decimal number, its workload name
and its probe name. A dash means there is no alias in that column. The build
compiles the table into Blood with awk; the executable needs no sidecar file.

```sh
./meow -d --workload MEOW/clock.meow     # ticks reads the clock
./meow -d --probe probes/wait.meow       # event_tag reads the current event
./meow -d --probe probes/wait.meow > wait.masm
./meow -a --probe wait.masm > wait.meow
```

`record_enqueue`, `record_cancel`, `record_sleep` and `record_wake` report PID
transitions. They do not schedule a task or wait. Use `idle` to wait for a deadline.

Both `ticks` and `event_tag` encode `sys9`. The bytes carry no role.
Choose the mode for the program you mean to read or write:

- `-a` defaults to `--workload`. In `--probe`, a workload name such as
  `ticks` is an error. Likewise `event_tag` is an error in a workload.
  Both modes accept `sys0` through `sys255`, including unassigned numbers.
  Naming a call doesn't enable it on a particular machine or grant permission.
- Plain `-d` keeps its original output: `emit`, `lt`, `bytes`, otherwise
  `sysN` for system calls. The named modes use `sysN` when their column
  has no name. Disassembly omits comments and blank lines.

A MASM line is blank, a whole-line `#` comment, or one instruction. Use
spaces or tabs before an operand. `text` takes a JSON string; `num`, `load`,
`store`, `global`, `save`, `label`, `jump`, `unless` and `call` take a
nonnegative integer. The [label forms](#words-for-labels-and-adopt) also accept
words for `num`, `label`, `jump`, `unless` and `call`. The `adopt` directive takes
a quoted library name. All other instructions, including the names above,
take no inline operand: put their arguments on the stack first.

## Raw output, signed comparison and byte buffers

The hosted VM, RV64 cartridge kitchen and RV64 AOT support three named
workload instructions in the existing four-word encoding (RV64 adds a
fourth, `give`, below). Numeric aliases
still assemble; disassembly uses the names. None is a probe helper.

| Instruction | Stack | Example |
| --- | --- | --- |
| `emit` (`sys38`) | integer → nothing | `num 65` then `emit` writes A, not the digits 65 |
| `lt` (`sys39`) | x y → bit | `num 2`, `num 3`, `lt` leaves 1 |
| `bytes` (`sys40`) | n → byte buffer | `num 512`, `bytes` leaves 512 zero bytes |

`emit` writes exactly one raw byte, no newline or UTF-8 conversion.
It faults outside 0..255. Output may now contain NUL and invalid UTF-8.
`lt` returns 1 only when x is strictly less than y, using signed comparison
without subtracting. Both require integers. The existing integer ranges
still apply (64-bit hosted, 32-bit RV64). See [the byte sweep](tests/bytes-lt.masm).

`bytes` makes a zeroed buffer of n bytes, n in 1..1024; any other size
faults. The usual collection instructions work on it: `get` gives 0..255,
`put` (the "set") takes an integer 0..255 and faults on anything else, and
`size` gives n. Indices follow vectors, negative ones included, with the
same `list index out of range` fault. The size is fixed, so `append`,
`shift`, `remove` and `delete` fault.
On the hosted VM only, a buffer is always true (n ≥ 1), two buffers are
equal when they have the same length and bytes, `show` prints
`bytes[0, 255, ...]`, and a buffer cannot be a map key. On RV64 a buffer
is a handle, as vectors are, outside the portable integer subset (see the
profile notes under the RV64 section): the kitchen faults at `eq` on any
non-integer operand, a buffer included; AOT compares handles, so the same
buffer gives 1 and two different buffers give 0. On both, `unless` faults
on a buffer (it requires an integer), `show` prints the handle as a signed
integer, and a buffer used as a map key is a raw table key outside the
portable integer-key subset. See [the test](tests/buffers.masm).

**Giving bytes to a worker (RV64 only).** `fiber buffer offset len give`
(`sys41`) lets the root copy `len` bytes of her own buffer, from
`offset`, into a new buffer in an isolated worker's own pool, and resume
her with its handle as the value of her pending `sys20`. It is `sys21`
with a fresh buffer in place of an integer: the statuses are the same
(2, 3, 1, 0, or diagnostic -1). It is a copy: later changes by either
side are not seen by the other. The buffer belongs to her pool (4 per
pool) and is freed when she ends.

It refuses with **-2** (not 0, which already means she finished), resumes
no one and allocates nothing when: the handle is of an earlier life, she
is not an isolated worker, she is not waiting in `sys20` (never run,
plain `yield`, or cut by a slice), `len` is outside 1..1024, `offset` is
negative, the span passes the end of the root's buffer, or her pool is
full. A worker calling `give` faults. A non-fiber or the root's invalid
buffer faults the root, as for `sys21`. The hosted VM has no `sys20`, so it
refuses `give` as an unsupported system instruction. See
[the test](tests/give.masm).

## Words for labels, and `adopt`

A label can be a word: `label loop`, `jump loop`, `unless done`, `call twice`.
`num child` pushes a label's number for `fiber` or `sys2`. Words start with a lowercase ASCII
letter or `_`; later characters can also be digits. Numbered labels still work, in the same recipe.

`adopt "bytes"` brings in a library, `bytes.masm`:

```sh
./meow -a out/mine.masm MEOW/lib > out/mine.meow
```

```text
adopt "bytes"
num 2
bytes
num 0
call bytes.u16le
say
ret
```

The assembler looks beside the recipe first, then in the directory after it
(the current directory if you leave it out). It puts each library into the
program once, after the recipe, however many files adopt it. The kitchen and
the hosted VM see ordinary numbered MEOW and need nothing new.

To write a library, start the file with a label and follow these rules:

- **Shared labels** carry the library's name: `label bytes.u16le`. Anyone who
  adopts the library can call them.
- **Other labels are private.** Two libraries can both have a `loop`.
- **Labels are words,** never numbers. The assembler gives each one a number
  above any the recipe uses. To start a `fiber` or `sys2` worker at one, write
  `num child`. Don't guess its number: that isn't checked.
- **Use `store` and `load`,** which are fresh in every `call`. Numbered globals
  belong to the recipe, so `save` and `global` are refused.
- **End with `ret`, `fail` or `jump`.** So must a recipe that adopts something.

A library counts toward the program's instruction limit, used or not. `@line`
and fault messages count lines of the assembled `.meow`, which has the
libraries after the recipe and no comment or `adopt` lines. `meow -a` names the
file and line when something is wrong with a library or a label.

[`bytes`](MEOW/lib/bytes.masm) reads numbers and runs of bytes from a buffer.
Offsets count from 0. Running past the end faults as `get` does, and so does an
offset or a count below 0.

| Call | Stack |
| --- | --- |
| `bytes.u16le` | buffer offset → number, low byte first |
| `bytes.u32le` | buffer offset → low high: two 16-bit halves, high on top |
| `bytes.same` | a a_offset b b_offset n → 1 if the n bytes match, else 0 |
| `bytes.match` | buffer offset text → 1 if the text's bytes are there, else 0 (RV64) |

[`fat16`](MEOW/lib/fat16.masm) adopts `bytes`. In the RV64 disk kitchen,
the root can read a regular file of at most one sector:

```text
adopt "fat16"
num 512
bytes
store 0
load 0
text "2026    TXT"
call fat16.read
say
ret
```

`fat16.read` takes the caller's 512-byte buffer and an exact 11-byte
short name (uppercase, space-padded, no dot). It returns the byte count
0..512, -1 for no match, -2 for an invalid name length, unsupported
geometry, malformed entry/chain or I/O failure, or -3 for a declared
length above 512 (without walking that chain). Only the first count
bytes are file data. The rest, or the entire buffer on failure, is
scratch. Reuse the same buffer on the next call.

Like [the scenic reader](MEOW/scenic.masm), this reads the fixed root
of a small FAT16 superfloppy with 512-byte sectors, one sector per
cluster, a 16-bit sector count, one or two FATs (reads the first),
and up to 512 entries in whole root sectors. Empty files must have
start cluster zero. The library does not validate file contents.

## Following a Blood Trail

The trace and stats modes write the boot to stderr. Trace writes one JSON object
per recorded event to stdout: event, pid, t_ns (monotonic nanoseconds relative to
trace start, including instrumentation overhead). Enqueue rows also carry
`"enqueue_source":"recipe"`. Treat a missing source as unknown, even if
another row in the file has one. Earlier versions inferred queue activity
from globals 1 and 2. Old recipes still run, but must opt in to emit these
events. Moving a vector between globals no longer changes the trace.

A recipe announces an enqueue or cancellation **after** updating its queue
and binds a positive PID (1..2147483647) to a live, inactive fiber with
`sys7`. The binding survives yield. The runtime observes resume, yield,
fault and completion of bound fibers; unbound fibers run silently.
Bindings and queue announcements are the scheduler’s claims, not proof
of queue contents or unique identity. The recipe owns PID allocation.

The wait probe counts **enqueue, resume, cancel, yield, fault, done** in that
order (tags 0–5). Julia gives [9,8,1,5,1,2]. Eight completed waits go into
buckets cut at 1, 10, 100 and 1000 microseconds (boundary goes into the higher
bucket). PID 4 was cancelled before running; it contributes no sample.
The stats field waiting counts remaining timers; lost counts records beyond
the first 4096. The CLI buffers output until the workload finishes.

| Probe instruction | Effect |
|---|---|
| sys9 / sys10 | Push current event tag / timestamp in ns |
| sys11 | Count this event |
| sys12 | Pop elapsed ns into the histogram |
| sys13 | Record this event |
| sys14 / sys15 | Pop and save a timestamp by PID / consume it and push it |

Observer probes run once per event. The verifier permits at most 128 instructions,
eight stack slots, forward-only unless, label, nonnegative num, sub, eq, drop,
these seven helpers and empty-stack ret. Paths must agree on depth. Missing or
duplicate timers, more than 4096 simultaneous timers and subtraction underflow
fail the probe. No network, sleeping or callbacks into the workload.

The separate bpf command accepts only the predicate **sys9; num N; eq; ret**
for N in 0..2147483647. Output is five raw little-endian eBPF instructions,
not ELF: R1 points to an aligned u32 event tag, R0 returns a boolean.
This is an offline code generator, not a kernel loader or a kernel verifier.

## Reading keys

Workloads read keys with sys14 (see the workload table under the clock): the
next byte, or -1 if none is waiting. It never blocks. On RV64 it checks the
16550 UART once. The hosted VM replays a finite stdin fixture rather than live
input: it reads stdin to EOF on first use, so `printf hi | ./meow FILE`
supplies two keys and then -1.

Waiting for a key is recipe policy. Poll, and on -1 park until a short
deadline (`sleep_until`), so the scheduler can run other cats and wake sleepers
on time. Don't requeue with a bare `yield`: each empty poll logs yield,
enqueue and resume, and that filled the 256-event trace before a key held back
550 ms arrived. A blocking read would stall the whole kitchen: with a key held back 550 ms, a 100 ms sleeper slept
522 ms and every sleeper missed its deadline.

On RV64 in clock mode the root can instead wait with `sys4`, giving the next
sleeper's deadline: it returns the first key, or -1 at that deadline, and the
wait costs one MEOW instruction however long it lasts. A received byte wakes
the hart through the PLIC, so a key isn't held back until the deadline. A byte
that is already waiting, or arrives with the alarm, is returned, never lost.
The deadline follows the `sys10` rules.

- `tests/keys.masm` polls for 104 and 105, then sees -1, for `hi` on every backend.
- `tests/keywait.masm` is the clock recipe with a cook that checks nine times,
  with eight 50 ms naps between, for a key that never comes. `rv64/check_keywait.py` requires
  each sleeper to wake within 1 ms of its deadline.

## Pack a cat to go

```sh
./meow-build MEOW/julia.meow -o julia
./julia
```

This builds a native executable for the build host with the decoded program
and VM inside. It needs compatible system libraries, not Blood or the input
file, to run. Text operands enter generated source only as numeric UTF-8 bytes.
Instruction dispatch still happens in the VM; this is packaging, not native
lowering of each opcode.

## Compile a probe

```sh
./meow llvm probes/wait.meow > wait.ll
clang -O2 llvm/replay.c wait.ll -o replay
./replay wait < tests/julia.tsv
```

LLVM lowering supports the observer subset and the tag predicate. The test
host supplies the helpers and synthetic timestamps. It checks both examples
at -O0 and -O2. This does not lower Julia itself to LLVM.

## WebAssembly

With Clang's wasm32 backend, wasm-ld (or WASM_LD) and Node 22:

```sh
mkdir -p out
sh wasm/check.sh out
```

The optional output directory keeps both modules. No npm packages or WASI.
Call purrf_probe(0, kind, pid, now_ns) with BigInt for the last three arguments.
The resume module has no imports. The wait module uses the five host helpers
in wasm/replay.mjs. Only probes compile to WebAssembly, not the VM.

## Julia on bare-metal RV64

```sh
sh rv64/build.sh
sh rv64/boot.sh
sh rv64/test.sh
```

Requires Blood 0.0.29, Clang with RISC-V support, ld.lld and
qemu-system-riscv64. Tests also use Python 3 with Hypothesis, and GNU
timeout/sed.
[QEMU virt](https://www.qemu.org/docs/master/system/riscv/virt.html), one hart,
128 MiB RAM, no firmware, disk, network, libc or guest interpreter. Entry at
0x80000000 sets the stack, clears BSS and enters compiled Julia. The default
output is out/julia.elf. To compile another trusted input in the same subset,
run sh rv64/build.sh INPUT.meow OUTPUT.elf (or OUTPUT.bin for a flat image) and sh rv64/boot.sh OUTPUT.elf.

Blood runs on the host. It lowers MEOW to LLVM blocks, including arithmetic,
branches and calls. Returns and fiber changes dispatch by saved continuation.
Freestanding C helpers provide tagged values, fixed storage, fiber state,
tracing, serial output and the QEMU finisher. Julia owns the process table,
scheduling, cancellation, fault handling and reaping. Cooperative only; no
timer preemption, memory isolation or general-purpose OS services.

This is a trusted Julia demo profile, **not a sandbox**. Use small integers
(32-bit including intermediate results), integer tests and keys, NUL-free
text and numeric or handle equality. No arbitrary arithmetic on handles.
A checked fault in a child, collection errors and full stacks included,
ends that child; its `resume` gets the diagnostic and -1, as on the host
VM, though the wording can differ. Nothing the child changed is rolled
back. A parent with no room for those two words faults instead, at its own
`resume`. A root fault or a machine trap panics. An isolated worker that
runs out of fuel faults like any other child.
Limits: 8 task slots including main, 8 frames and 32 operands per task,
8 slots per frame, 16 collections of 16 entries per pool, and 4 byte buffers
of up to 1024 bytes per pool (a fifth `bytes` faults: `out of byte buffers`).
Ordinary fibers share one pool with the root; those objects last until reboot.
An isolated worker's pool, buffers included, is private and freed when she ends.
A child's slot is reused once it finishes or faults, with a new generation
in its handle. A handle from an earlier generation is a finished fiber
whatever holds the slot now: `resume` gives 0 and binding a PID is a fault.
Each live child reserves one of the 16 crash records, so `fiber` and `sys2`
are refused (`out of tasks`) when kept plus reserved records would pass 16.
The guest records up to 256 events and prints @kind:pid:cycle after boot;
the counter is guest rdcycle, **not nanoseconds**. No wall-time claim.

When either the cycle or clock trace fills, the guest keeps running. On
normal exit it prints the first 256 events and, only if events were lost,
one final `@dropped:N` line (positive decimal count, saturating at uint64
maximum, LF terminated). An open interval at the cutoff describes the last
recorded state, not the task's final state. The footer counts missing events,
not elapsed time. Panic output does not pass through normal trace export.

The tests boot Julia at -O0 and -O2 and compare all 499 bytes and 26 events.
Then they cancel the soufflé instead of the vacuum in MEOW alone. The vacuum
must run, and the new transcript must match the host VM.

## The kitchen: MEOW cartridge ABI v0

An alternative to compiling a new native image for each recipe. The same
flat kernel decodes raw .meow at boot; QEMU transports the file unchanged
via -initrd. There is no filesystem, ELF application loader or guest shell.

```sh
sh rv64/kitchen.sh
sh rv64/boot.sh out/kitchen.bin MEOW/julia.meow
./build.sh
sh rv64/stock.sh > out/stock.masm
./meow -a out/stock.masm > out/stock.meow
sh rv64/boot.sh out/kitchen.bin out/stock.meow
```

* Entry: one trusted raw cartridge or boot archive from the virt device tree's /chosen
  linux,initrd-start and linux,initrd-end. No arguments or inherited object
  handles. Execution begins at instruction zero with empty stack and unset
  locals/globals. Serial output is implicit; say adds LF and show does not.
* Wire format: one case-sensitive MEOW instruction per nonblank line, CR,
  LF or CRLF. ASCII space/tab/form-feed/vertical-tab separate nibbles.
  Text is NUL-free UTF-8. Use the 31 base instructions or the workload extensions below. Limit 64 KiB,
  2048 instructions and 4096 decoded text bytes per image, including terminators, signed
  32-bit numbers, integer truth and equality, explicit ret. The root and
  ordinary fibers share 1,000,000 instructions between waits. The budget is
  full again after a `sys4` or `sys10` that reached WFI with no enabled
  wake-up pending just before it. A deadline already past, or a key already
  queued, gives nothing back.
  The fixed pools and trusted-input constraints above still apply.
* call saves a continuation and supplies fresh locals on the same operand
  stack. fiber pops an initial value then a label, and returns a handle.
  The child starts with just that value. Globals and collection handles
  are shared. resume consumes a handle. yield preserves the next PC, frames
  and stack and returns 1 to the caller. Completion returns 0. A child's
  explicit fail with a text message returns a diagnostic followed by -1.
  Returning from the root finishes the trace and exits. Invalid input or
  exhausted pools can stop the whole guest with ! and a failed exit.
* Julia owns scheduling. The optional reconstitute.masm fragment saves
  a queued process record in global 3, then calls Julia's usual cancellation
  and scheduling code. It restores the retained, unstarted fiber under the
  same PID and runs the scheduler again. It cannot rewind a completed fiber.
  The reference trace gains enqueue, resume and done for PID 4, in that order.

## Clock ritual: three sleepers and a cook

```sh
sh rv64/kitchen.sh
sh rv64/boot.sh out/kitchen.bin MEOW/clock.meow
sh rv64/build.sh MEOW/clock.meow out/clock.elf
sh rv64/boot.sh out/clock.elf
```

[The recipe](MEOW/clock.masm) implements sleep_until, a ready FIFO and
a list of sleepers in MEOW. Deadlines are 300, 100 and 200 ms from a common
epoch on QEMU virt. The cook gets two turns while the others sleep. Expect
wake order 2, 3, 1. A late dispatcher drains due timers without extra waits.
CI uses QEMU virtual time so host load doesn't change the expected waits.

The RV64 workload and observer probe have **separate syscall namespaces**.
These are workload instructions, not probe helpers. The clock calls are RV64 only:

| MEOW | Stack | Meaning |
| --- | --- | --- |
| sys0 | diagnostic → fault-number slot generation | Identify a retained diagnostic by handle, not by text (RV64 root only) |
| sys1 | fault-number → diagnostic or 0 | Retrieve a retained diagnostic by boot-local number (RV64 root only) |
| sys2 | label integer → fiber | Create an isolated worker (RV64 root only); resume it separately |
| sys3 | fault-number → | Retire a retained diagnostic so its storage can be reused (RV64 root only) |
| sys4 | deadline → byte or -1 | Root waits for the next key or this tick, whichever comes first (RV64, clock mode) |
| sys5 | pid → | Announce enqueue (hosted and RV64) |
| sys6 | pid → | Announce cancellation (hosted and RV64) |
| sys7 | pid fiber → fiber | Bind a PID for subsequent transitions (hosted and RV64) |
| sys8 | — | Root opts into clock mode once, before events and other clock calls |
| sys9 | → ticks | Read hart 0's monotonic mtime, mod 2^30 |
| sys10 | deadline → | Root idles until this tick, at most 2^29-1 ahead; now and past deadlines return immediately |
| sys11 | x y → bit | 1 when y is after x, across the wrap |
| sys12 / sys13 | pid → | Record sleep / wake for a positive PID |
| sys14 | → byte | Next input byte, or -1 if none is waiting (hosted: stdin replay; see Reading keys) |
| sys16 | index value → 1 or 0 | Post an integer through the caller's send right at index 1 to 4; 0 if the mailbox is full or the right is stale (RV64) |
| sys17 | → value 1, or 0 | Take the caller's mail, or 0 if there is none (RV64) |
| sys18 | fiber → endpoint | The live fiber's endpoint (RV64 root only) |
| sys19 | holder index endpoint → | Put that endpoint in the holder's send right at index 1 to 4, replacing what was there. The holder is a live fiber, or 0 for the root itself (RV64 root only) |
| sys20 | integer → integer | Yield the integer to the parent and wait; continue with the integer the parent sends (RV64 child only) |
| sys21 | fiber integer → integer 2, or 3, 1, 0, diagnostic -1 | Resume the fiber, sending the integer. Status 2 means she yielded one with `sys20`, 3 that her slice ran out (see Slices); the rest are as for `resume` (RV64) |
| sys32 | → count | Number of images including the root (RV64) |
| sys33 | index → name or 0 | Immutable image name, or 0 if absent (RV64) |
| sys34 | index integer → handle or 0 | Start an isolated worker at the first instruction; absent images and index 0 return 0 (RV64 root only) |
| sys35 | text index → byte or 0 | The byte at that index, counted from 0, or 0 at or past the end (RV64) |
| sys36 | fiber → 1 or 0 | End a suspended child. Nothing in her runs again, and her slot is free. 0 if that life is already over. It logs nothing: announce a bound PID with `sys6` first (RV64 root only) |
| sys37 | n → | Give each isolated worker at most n instructions per turn, or 0 for no limit, the default (RV64 root only) |
| sys40 | n → bytes | `bytes`: a zeroed byte buffer of 1..1024 bytes (hosted and RV64; RV64 keeps 4 per pool) |
| sys41 | fiber bytes offset len → status, or -2 | `give`: copy a span into a new buffer in a waiting isolated worker's pool and resume her with it, as `sys21`; -2 on refusal (RV64 root only) |
| sys42 | index → 0, -1, or grant 1 | `image_grant`: 0 if the image takes no file (or is absent), -1 for a file app with no grant, else its padded 8.3 grant as text under a 1 (RV64; like `sys33`, any task may ask; a native image has no archive and gets 0). See rv64/disk/README.md |
| sys230 / sys231 | bytes sector → 1 or 0 | Read a sector into / write it from a 512-byte buffer; any other size returns 0 (opt-in `MEOW_DISK` kitchen, root only; see rv64/disk) |

**Words through a turn (RV64).** `yield` and `resume` keep their meaning.
Without slices (`sys37`, below) `resume` returns only 1, 0 or -1; with
them it can also return 3, or the `integer 2` of a cut `sys21` or `give` turn.
Both directions carry one integer, for every fiber, not only isolated
workers: a handle or string is refused as with any other integer operand.
`sys21` sends a value into the turn it starts: a child waiting in `sys20`
continues with it, and on a child's first turn it sits above her start
integer. A child answers with `sys20`, which reaches the parent as the word
under status 2, so a reply of 0 is still a reply. The two must match. A
plain `resume` of a child waiting in `sys20` faults her at that `sys20`, and
`sys20` in a turn that came from a plain `resume` faults her too; either way
the parent sees the usual diagnostic and -1. `sys21` on a child waiting at
a plain `yield` is the caller's fault, since nothing would receive the
value.

A child chooses how she gives up her turn, so let the last status choose
the next call. After **2** she is waiting for a value: use `sys21` or
`give`. After
**1** she yielded plainly: use `resume`. A root that sends `sys21` to a cat
who napped with a plain `yield` faults itself, and a root fault ends the
boot.

**Slices (RV64).** After `n sys37`, an isolated worker's turn ends once she
has run n instructions, even if she never yields. The cut comes before her
next instruction starts, and the parent's `resume`, `sys21` or `give`
returns **3**.
Resume her with plain `resume`: the turn goes on where it stopped, and the
instruction she hadn't started runs first. A turn begun with `sys21` or
`give` can still answer with `sys20`, so plain `resume` can then return
`integer 2` as well as 3. `sys21` to a cut-off cat is the caller's fault,
like `sys21` after a plain `yield`; `give` to a cut-off cat instead
returns -2 and changes nothing. Each turn starts a fresh slice,
and fuel still limits her whole life. The root and ordinary fibers are
never cut off. This is preemption by instruction count in the runtime, not
by a hardware timer.

`rv64/talk_lives.py` holds random conversations between the root and up to
eight cats on the host build of the kitchen, and checks every line against a
small model. Both sides keep a marker under the words they exchange, so an
extra or missing word shows at once. `TALK_RANDOM=1` tries new ones.

`rv64/buffer_lives.py` checks successive workers in the same slot against
fresh Python byte arrays. A return, a fault and a kill must all give the
next worker four clean buffers. One case goes from 1024 bytes to 1 and
back to 1024: the last byte must be zero even though the middle worker
couldn't see it. `BUFFER_RANDOM=1` tries new histories.

`rv64/slice_lives.py` runs random programs for two cats with no slices, then
with a slice of 1 and with a random slice for each cat, switching cats at
every cut. Everything each cat prints, her answers, her faults and the line
where her fuel runs out must match the uncut run. `SLICE_RANDOM=1` tries
new programs.

**Read-only boot archive.** From the repository root, run
`sh rv64/test_images.sh` for two boots of the same kitchen and
[MEOW supervisor](tests/archive/supervisor.masm). The second archive changes
just the greeting. To pack your own already assembled files:

```sh
python3 tools/pack_archive.py boot.cat supervisor=root.meow hello=hello.meow
sh rv64/kitchen.sh out/kitchen.bin
sh rv64/boot.sh out/kitchen.bin boot.cat
```

The first entry (index 0) runs on boot. A raw recipe is still accepted as a
single image named `main`. The total initrd limit remains 64 KiB. The
[packer](tools/pack_archive.py) describes the framing: 1–8 entries with
unique case-sensitive names matching `[A-Za-z][A-Za-z0-9_-]{0,30}`.
The loader validates all entries before starting the root. Each image has
its own labels and literal pool; all lives of an image reuse its code.
The kitchen reserves space for eight decoded images even with a raw boot.

`sys34` gives the new worker one integer on its stack. As with `sys2`,
it waits for the root to resume it. The same task, fuel, mailbox and
retained fault limits apply across the whole boot. Its diagnostic starts
with the image name and a colon, even after slot reuse. The loader tracks
which code to run; MEOW chooses when to start, resume or replace a worker.
These are trusted programs sharing one address space. At the
[prompt](MEOW/curiosity.masm), `ls` names them, `run NAME` runs one until
it finishes or faults, and `spawn NAME` runs one in the background. There is no dynamic unloading. A native image has no
archive: it answers as a boot with one image named `main`.

**Mail (RV64).** Each life has a one-word mailbox and four send rights. An
endpoint is `generation<<8 | slot`, a positive integer: the root's record of
one life. Nobody posts to an endpoint directly. The root grants a right with
`sys19`, and `sys16` names an index in the caller's own table, so an integer
a worker makes up, or copies from another, reaches nobody she wasn't
granted. An index of 0, above 4 or with no right there is a checked fault.
A post through a right to an earlier generation returns 0. A new life
starts with an empty mailbox and no rights, so mail and rights meant for a
cat never pass to her replacement. A take checks there is room for both
words before it removes the mail. `sys19` refuses an endpoint of zero or
below, and `sys18` refuses once a slot's generation no longer fits (about 8
million lives). Workers still share one address space; they share no MEOW
collections.

`rv64/mail_lives.py` starts, restarts, mails and crashes cats at random on a
host build of the kitchen and checks every answer against a small model. Old
endpoints stay in play after their cat is gone, granted to new cats and to
the root. It replays the same histories each run; `MAIL_RANDOM=1` tries new
ones. The host build has no board, interrupts or native image.

The guest keeps the small integer profile, so ticks wrap. `sys9` reads
mtime mod 2^30 (about 107 s at 10 MHz), which means that a reading plus
any delay below 2^30 is still a 32-bit integer. Ticks are serial numbers,
as in RFC 1982: y is after x when it is 1 to 2^29-1 ticks ahead (about
53.7 s). Compare ticks with `sys11`, never with integer `<`. `sys10`
reaches the deadline on the 64-bit hardware clock, so a boot may run
indefinitely. Keep each sleep below 2^29 ticks, and split longer waits
into shorter sleeps: a single 60 s wait returns at once. An old deadline
is only known mod 2^30, so one more than half a wrap in the past may read
as future, and one a whole wrap ago reads as now. Step a long schedule
from a fresh `sys9`, not by adding a period to a deadline forever, because that sum
leaves the integer profile. Arguments outside 0..2147483647 fault. Event
lines keep full 64-bit ticks.

The one-shot timer wakes the hart, not a specific fiber. MTIE is enabled
with global MIE clear across WFI so an alarm cannot be handled just before
the hart goes to sleep. The delivery window after WFI lets the machine trap
acknowledge the alarm and return. Unexpected traps panic. The one-shot wake
alarm doesn't preempt ordinary fibers: an ordinary fiber that never yields can monopolize a
native image or exhaust the kitchen’s shared budget. Isolated workers can
be cut off by instruction count with `sys37`.

**Faults in a cat.** A checked fault in a cat other than the root, such as an
empty stack, a bad handle, a full collection or an unset slot, ends that cat
only. Its parent's `resume` pushes the diagnostic, then -1, exactly as the
hosted VM does (`line 14 (drop): pop from empty list`), and the parent carries
on. The failing instruction is abandoned. A root fault, exhaustion of the
kitchen’s shared budget or a machine trap still stops the machine with a fond.

**Retained Fond (RV64).** A contained fault copies its diagnostic into a
boot-local record outside the task slot. The parent still receives a string
handle followed by -1. The record also holds the slot and generation, tracing
PID, source line, opcode, frame depth and raw stack words at fault time.
The words are not a deep copy of any referenced collections. A full parent
that faults during delivery has its own record if it is a child too.

The root can use `sys0` on the exact returned handle (an ordinary string
with the same bytes is not a diagnostic). Generation is on top. `sys1`
accepts a signed 32-bit number; an unknown number returns integer zero.
[The ritual](tests/retained.masm) faults slot 2 before slot 1 at the same
instruction. Both PIDs are zero and the messages match byte for byte, but
each lookup returns the original identity.

Fault numbers start at 1 and are never reused within a boot. The table holds
16 faults, and each live child reserves one record until it finishes or
faults. Records don't change, and the runtime never evicts one: the root
decides with `sys3`, which takes a fault number. After that `sys1` returns
zero for the number. The message handle holds the number, not an address, so
showing it or passing it to `sys0` is a checked fault, even after another
crash takes the storage. In the root that stops the machine; keep the number
and ask `sys1` first. Retiring an unknown or already retired number is a
checked fault too. [The ritual](tests/retire.masm) keeps fault 1 while 39
later crashes come and go.

These calls do not emit a serial dump or alter the terminal format. The
hosted VM and `meow rehearse` do not accept them.

**Shedding (RV64).** Use `sys2` in place of `fiber` when the worker needs
only a signed 32-bit starting value. Only the root can create, bind or
resume a live isolated worker. The worker can use its own locals, vectors
and maps, but cannot read or write globals, spawn children or resume another
task. These restrictions keep collection handles inside the worker. Its
private pool survives a yield. On return or fault the guest resets the pool
after recording any Fond, before delivering the result. Raw stack words
in a Fond are evidence, not a way to recover an old collection.

Ordinary `fiber` still shares objects and globals. A root that passes a
handle as the initial value to `sys2` faults at admission.

**Worker fuel (RV64).** Each `sys2` worker gets 4096 MEOW instructions
for its whole life, not per resume. Both the kitchen and the native image
charge one before each instruction, including labels and jumps. Instruction
4097 faults with `worker out of fuel` before taking effect. Its line and
opcode appear in the diagnostic. The parent can restart the worker with
a fresh budget or decline.

Workers do not spend the kitchen’s shared budget, and a root wait doesn't
refill theirs. The native image has no shared limit. This bounds an isolated worker’s instruction count, not the
time spent inside an instruction or waiting on I/O. It is not preemption.

**Nine Lives (RV64).** [The supervisor](tests/nine-lives.masm) puts PID 2
to sleep, keeps a 7 on its stack and starts PID 1 with input 9. A nonzero
input makes the worker underflow its stack. The supervisor names the fault
it is answering, decrements the input and starts a fresh worker. After nine
restarts the input is zero and the worker returns cleanly. The root reads
the first Fond again and wakes PID 2 on the original schedule.

Run `sh rv64/test.sh` to compare this with a zero retry budget. Only the
budget changes: the first fault is identical but MEOW prints `decline 1`.
[The checker](rv64/check_supervisor.py) requires a complete trace, including
the sleeper waking less than 1 ms late in QEMU virtual time. A separate
[pool test](tests/shed-reuse.masm) parks six siblings so slot 7 must serve
three lives in a row, each starting empty and filling all 16 collections.

**Terminal Fond.** A panic prints `!`, then what the cat was holding, and exits 1:

```
!
@fond:runtime                      or  @fond:trap:mcause:mepc:mtval
@line:N                                source line, left out if none ran yet
@task*:slot:pid:sp:fp:active:closed    (* marks the running slot)
@stack:slot:value...                   bottom first, raw 64-bit words
```

One `@task`/`@stack` pair per slot in use. Stack values are raw words printed
unsigned: -1 is 18446744073709551615, and a string, vector, map or fiber is a
large number whose top byte is its type tag (0x81 to 0x86; 0x85 is a retained diagnostic, by fault number; 0x86 is a byte buffer). Trap registers appear only when
`kitchen_trap` itself panicked on an unexpected cause; after an acknowledged
alarm they still describe that alarm, so a later runtime fault says `runtime`.
A fault while writing the fond stops without finishing it.

Clock streams start after the transcript with `@clock:mtime:10000000` and
use `@kind:pid:ticks` (LF, decimal; 100 ns per tick). Without sys8 the third field is cycles.
When at least one event is recorded, `@enqueue:recipe` precedes the first
frame, after the clock header if present. This marks the source of all
enqueues in this capture. It takes no event slot. Older unmarked captures
have unknown enqueue provenance. Kinds 0–5 are enqueue, resume, cancel, yield,
fault, done. Kinds 6–9 are sleep, wake, interrupt, idle. PID 0 is the hart.
A sleeper yields before sleep and wakes before enqueue. Count ready wait
from enqueue to resume, not from sleep. Idle to interrupt measures the
wait interval including setup and trap overhead, not just WFI residency.
