#!/bin/sh
# Run from the repository root. No guest firmware or C library.
set -eu
src=${1:-MEOW/julia.meow}
out=${2:-out/julia.elf}
opt=${3:--O2}
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
mkdir -p "$(dirname "$out")"
awk -v lang=blood -f parser/grammar.awk parser/meow.grammar > "$work/lower.blood"
cat parser/parser.blood rv64/lower.blood >> "$work/lower.blood"
blood run --offline "$work/lower.blood" < "$src" > "$work/julia.ll"
case "$out" in *.bin) set -- -Wl,--oformat=binary;; *) set --;; esac
clang -DMEOW_TEST_KEYWAIT="${MEOW_TEST_KEYWAIT:-0}" \
    --target=riscv64-unknown-elf -march=rv64im -mabi=lp64 -mcmodel=medany \
    "$opt" -ffreestanding -Wall -Wextra -Werror -Wno-override-module -nostdlib \
    -T rv64/link.ld -fuse-ld=lld rv64/entry.S rv64/board.c rv64/runtime.c \
    "$work/julia.ll" -o "$out"
