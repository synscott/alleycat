# Curiosity: who decides, who enforces?

**A program is not a process.** Replace `hello` in the boot archive and the
same MEOW supervisor prints a different greeting. Start it twice and the
two lives share instructions but not stacks. The [archive test](../rv64/test_images.sh)
checks the swap; [Nine Lives](../tests/nine-lives.masm) shows who decides to restart.

## 1. What do we trust?

Both RV64 paths boot trusted programs on one hart in machine mode. There
is **no hardware boundary between the kitchen and a worker**. The MEOW
supervisor is trusted with policy. The native runtime enforces the language
rules. Neither path is a sandbox for arbitrary native code.

- **Kitchen:** [entry](../rv64/entry.S) starts the board; the
  [loader](../rv64/loader.c) validates and decodes every image before the
  first MEOW instruction, then interprets the selected image.
- **Ahead of time (AOT):** [Blood on the host](../rv64/build.sh) lowers one
  program to LLVM IR. The generated code replaces the decoder and dispatch
  loop, not the shared [runtime](../rv64/runtime.c). No archive here.
- **First Paw** is a [separate hardware experiment](../rv64/protection/README.md).
  Machine mode changes physical memory protection (PMP) windows and catches
  a user-mode store fault. The companion timer experiment preempts two
  U-mode calculations. Neither experiment runs MEOW workers.
- **Third Paw** is an opt-in kitchen build in the same directory. A MEOW
  supervisor dispatches two arithmetic MEOW workers in U-mode. The normal
  shell and ordinary worker paths do not use this mechanism.

## 2. What runs?

An **application** is a program image with its own labels and literals.
A **task** is a live execution: slot, generation, continuation, stack and
frames. A PID is a trace label, not a handle. Ordinary fibers share globals
and collections. An **isolated worker** starts with one integer and a private
arena, cannot access globals, spawn or resume, and runs only when root resumes it.

The **root** starts in image 0. The **supervisor** is MEOW code using root's
authority to decide admission requests, turns, deadlines and recovery.
The [archive example](../tests/archive/supervisor.masm) is scripted.
Launching an image creates a suspended worker; it does not schedule it.
`resume` returns 1 on yield, 0 on completion and a diagnostic followed by
−1 on a contained fault. A root fault ends the boot. If the root has set a
slice (`sys37`), an isolated worker's turn can also end with 3, cut off
before her next instruction, and continuing a cut `sys21` turn can return
her answer under 2.

## 3. Who can do what?

| Operation | Authority in the RV64 workload |
| --- | --- |
| List images | Any kitchen task can count and name images. Only root can launch one (`sys34`) or start a local isolated worker (`sys2`). |
| Send | Root makes a child endpoint and assigns a send right. Even root posts through one of its own four local indices. A missing grant faults; a full mailbox or stale destination returns 0. |
| Receive | Take from your own one-word mailbox. Root can hold grants but cannot be a reply endpoint. |
| Wait and inspect | Root alone enables clock mode, sleeps, waits for a key or deadline, and inspects or retires retained faults. |
| Console | Output and nonblocking input (`sys14`) need no grant. Mail authority is **not** device authority. |

## 4. What survives a turn or a life?

- **Boot:** up to eight images in one 64 KiB input. Decoded storage is
  reserved per image slot, not per launch. See the [reference](../REFERENCE.md)
  for instruction and text limits. A saved program counter identifies the image too.
- **Life:** eight task slots **including root**. Yield preserves frames,
  mail, rights and remaining fuel. A replacement gets a new generation,
  no mail or rights and a fresh worker arena. An old handle resumes to 0.
- **Time:** 4,096 instructions per isolated life on either path. Kitchen
  root and ordinary fibers share a million between qualifying waits; AOT
  has no shared limit. Fuel is not preemption; an opt-in slice (`sys37`)
  is, by instruction count. An alarm wakes the hart; MEOW still chooses the
  next task.
- **Evidence:** each live child reserves one of 16 Fond records. A fault
  converts the reservation into a kept record outside the slot. Only
  explicit retirement frees it. A record is not a copy of the whole arena.
  See [supervision](supervision.md) for lifetime and exhaustion tests.

## 5. What would a board port replace?

Start with [boot](../rv64/boot.sh), [entry](../rv64/entry.S), the
[RAM map](../rv64/link.ld) and [initrd handoff](../rv64/fdt.c).
The device tree supplies archive bounds, not device discovery.
[Board code](../rv64/board.c) assumes QEMU virt's serial port, interrupt
routing, 10 MHz timer and test finisher. Check the clock units and trace
header together. Re-run key, deadline and rollover tests on the new board;
a host-side model cannot verify interrupts. Check PMP separately.

## 6. What should leave C? (Proposed, not shipped)

Ask three separate questions in review. **Can MEOW express this?** If not,
would one general operation unlock several uses? **Who needs privilege?**
Moving logic to MEOW is not a hardware boundary. **If native, can Blood
do it freestanding?** Count the host dependencies as well as the C removed.

For example, consider `run hello`:

| MEOW expressiveness | Authority | Native implementation |
| --- | --- | --- |
| A byte reader would let the shell match typed names itself. | A broken root shell could still launch any worker image. To narrow that power, let a child shell request a launch and have the supervisor check the image against its own list. Test that a refused request creates no task. | Replacing the archive reader with Blood changes neither the command nor who can launch it. |

| Job | Why native today | What would justify moving it? |
| --- | --- | --- |
| Boot framing | Something must locate the first program before MEOW runs. | Link a freestanding Blood reader without a host runtime. Pass the same malformed archives and greeting swap. With bounded byte access, let MEOW parse the remaining directory. |
| Names, requests and replies | The runtime supplies names and one-word delivery, not command policy. | Keep name matching and reply deadlines in MEOW. Show a late reply cannot satisfy the next request while a sibling still wakes on time. |
| Dispatch, admission and grants | Callers must not be the ones enforcing their own limits. | Try Blood behind the same interface. Keep the mail model, stale-handle and fuel tests green. Changing languages alone does not reduce privilege. |
| Trap entry, protection and devices | Privileged registers and raw hardware access need a trusted boundary. | Keep the privileged instructions there. Move driver policy out when device permissions and safe transfer buffers exist. |

**Integration test to aim for:** type `ls`, `run hello`, `ls`. Swap just
the greeting and repeat. Then contain a hardware fault from a launched
worker, retain its identity and run a sibling with its data intact, all
in the same boot. The archive and First Paw prove different halves today.
