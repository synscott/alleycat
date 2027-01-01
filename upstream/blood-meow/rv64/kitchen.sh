#!/bin/sh
# Compile once. No MEOW application is an input to this link.
set -eu
out=${1:-out/kitchen.bin}
mkdir -p "$(dirname "$out")"
set --
if [ "${MEOW_DISK:-0}" = 1 ]; then
    set -- -DMEOW_DISK rv64/disk/driver.c
fi
clang -DMEOW_TEST_KEYWAIT="${MEOW_TEST_KEYWAIT:-0}" \
    --target=riscv64-unknown-elf -march=rv64im -mabi=lp64 -mcmodel=medany \
    -Os -ffreestanding -Wall -Wextra -Werror -nostdlib -T rv64/link.ld \
    -fuse-ld=lld -Wl,--oformat=binary rv64/entry.S rv64/board.c rv64/runtime.c \
    rv64/fdt.c rv64/archive.c rv64/loader.c "$@" -o "$out"
