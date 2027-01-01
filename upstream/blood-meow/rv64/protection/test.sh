#!/bin/sh
# Opt in from the repository root with sh rv64/protection/test.sh.
set -eu
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
sh rv64/protection/build.sh "$work/first-paw.elf"
timeout 10 sh rv64/boot.sh "$work/first-paw.elf" > "$work/serial"
cmp - "$work/serial" <<'EXPECTED'
worker U: wrote 73, store to sibling trapped (cause 7)
sibling U: read 7, wrote 8, returned (cause 8)
EXPECTED
cat "$work/serial"

sh rv64/protection/build-preempt.sh "$work/preempt.elf"
timeout 10 qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none \
    -display none -monitor none -serial stdio -nic none -kernel "$work/preempt.elf" \
    -icount shift=0,align=off,sleep=off -d int,exec -D "$work/traps" > "$work/serial"
cat "$work/serial"
python3 rv64/protection/check_preempt.py "$work/preempt.elf" "$work/traps" "$work/serial"
python3 rv64/protection/test_slices.py
