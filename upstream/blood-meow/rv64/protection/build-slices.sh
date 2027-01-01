#!/bin/sh
# Opt-in kernel only; stock builds do not recognize the slice instruction.
set -eu
out=${1:-out/slices.bin}
mkdir -p "$(dirname "$out")"
clang --target=riscv64-unknown-elf -march=rv64im_zicsr -mabi=lp64 -mcmodel=medany \
    -Os -ffreestanding -fno-jump-tables -fno-stack-protector -Wall -Wextra -Werror \
    -DUSER_SLICES -nostdlib -T rv64/link.ld -T rv64/protection/user.ld -fuse-ld=lld -Wl,--oformat=binary \
    rv64/entry.S rv64/board.c rv64/runtime.c rv64/fdt.c rv64/archive.c rv64/loader.c \
    rv64/protection/switch.S rv64/protection/user.c -o "$out"
