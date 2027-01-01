# First Paw: one store the hardware refuses

Run from the repository root with the same Clang, LLD and QEMU as the
kitchen. This boots a separate, single-hart RV64 image on QEMU `virt`:

```sh
sh rv64/protection/test.sh
```

Machine mode (M) gives each program two 4 KiB physical memory protection
(PMP) windows: its code is readable and executable, its data readable and
writable. Neither window covers the other program or the UART. The rules
are unlocked so M can change them on dispatch. See the RISC-V machine
[specification](https://github.com/riscv/riscv-isa-manual/blob/main/src/priv/machine.adoc)
on PMP and naturally aligned power-of-two ranges.

1. The worker runs in user mode (U). It stores 73 in its own page, then
   tries the same store in the sibling's page. M checks the previous
   privilege, cause 7, the exact store instruction and the fault address
   reported by QEMU. Both pages must have their expected values: 73 and 7.
2. M switches both windows. The sibling starts in U, increments its 7
   to 8 and calls M. M checks the U-mode call (cause 8), its location
   and the new value before reporting success.

To see QEMU's own trap log, build and run the image directly:

```sh
sh rv64/protection/build.sh
qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none -display none \
    -monitor none -serial stdio -nic none -kernel out/first-paw.elf -d int
```

This is a fixed pair of stackless assembly programs, not MEOW task
isolation. There is no general context switch, register scrubbing, timer,
Fond or restart policy in this image. The kitchen hasn't changed.

## Second Paw: interrupt a calculation and resume it

The same test script also boots a second ELF. Run it separately with:

```sh
sh rv64/protection/build-preempt.sh out/preempt.elf
qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none -display none \
  -monitor none -serial stdio -nic none -kernel out/preempt.elf \
  -icount shift=0,align=off,sleep=off -d int,exec -D out/preempt.log >out/preempt.txt
python3 rv64/protection/check_preempt.py out/preempt.elf out/preempt.log out/preempt.txt
```

A sums 1 through 10,000; B sums 1 through 12,000. Neither yields. The
only call to M is the final `ecall`. The machine timer must interrupt both
loops before either finishes. On each trap M saves x1–x31 and `mepc` in the
current worker's frame, checks register markers and switches to the other
unfinished worker. Each dispatch resets both PMP windows and arms a new
deadline. This is RV64IM with no floating-point or vector state.

Use the indicated virtual clock: the short slice assumes a fixed time per
instruction, not a particular host speed. The timer is the guest's actual
`mtimecmp` interrupt, not a loop counter in either program. The test
compares UART with QEMU's own trap and execution logs. The first translated
block of each resumed worker must start at exactly its interrupted PC.
Both final sums must match. The number of interrupts is not prescribed.

This is a fixed two-worker scheduler in M-mode, not yet the MEOW supervisor
or the production kitchen.

## Third Paw: MEOW picks the next U worker

Run `python3 rv64/protection/test_slices.py` from the repository root with
the kitchen build tools and Blood. The first boot alternates two independent
[MEOW recipes](../../tests/slices) until both finish. They never yield.
The second reverses the order by changing **only** the MEOW supervisor.
The last two replace Mochi with an infinite loop and an overflowing add.
Neither stops Tofu from finishing. Each boot checks the sequence of timer
interrupts and user calls in QEMU's trap log against the console, then
checks that the supervisor's own alarm still works.

To see a boot directly:

```sh
mkdir -p out
./build.sh out/meow
sh rv64/protection/build-slices.sh out/slices.bin
for f in supervisor mochi tofu; do
    out/meow -a tests/slices/$f.masm > out/$f.meow
done
python3 tools/pack_archive.py out/slices.arc root=out/supervisor.meow \
    mochi=out/mochi.meow tofu=out/tofu.meow
qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none -display none \
    -monitor none -serial stdio -nic none -icount shift=0,align=off,sleep=off \
    -kernel out/slices.bin -initrd out/slices.arc
```

Only this experimental kitchen accepts `index sys240`. It runs one slice
of image 1 or 2. The root gets two integers:

| Result | Meaning |
| --- | --- |
| 0 3 | Timer interrupted the worker; another call continues it. |
| value 0 | Finished. The value is the top integer at ret. |
| line -1 | Interpreter fault, or line 0 for a hardware trap. |

Each index has one life per boot. A missing, oversized or finished image
is a caller error. These are **not** ordinary fiber handles. The trusted
M-mode supervisor still has its normal kitchen authority. Only workers
dispatched with this call run in U-mode. There is no AOT version, restart,
mail or Fond integration for these two lives.

The decoder copies up to 256 instructions per worker and rebases local
branches. PMP exposes three 4 KiB pages to U: shared interpreter RX,
that worker's decoded instructions R and its private stack RW. The integer
subset is num, load/store, label, jump/unless, ret, dup/drop, add/sub/eq.
It starts empty with 32 stack entries and eight locals. An uninitialized
load, unsupported instruction, invalid stack operation, signed overflow
or exhausted lifetime (4,096 instructions) ends that life.

The 50-tick quantum uses the same deterministic QEMU clock as Second Paw.
The timer can interrupt **inside** a MEOW instruction. M saves the whole
integer context, disarms the timer and restores the kitchen trap vector
before handing control to the supervisor. The fuel counter stays on the U
side: it bounds interpreted programs, not arbitrary native machine code.
