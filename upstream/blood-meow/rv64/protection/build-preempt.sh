#!/bin/sh
# Standalone QEMU virt proof. Run from the repository root.
set -eu
out=${1:-out/preempt.elf}
mkdir -p "$(dirname "$out")"
clang --target=riscv64-unknown-elf -march=rv64im_zicsr -mabi=lp64 -mcmodel=medany \
    -nostdlib -fuse-ld=lld -T rv64/link.ld rv64/protection/preempt.S -o "$out"
