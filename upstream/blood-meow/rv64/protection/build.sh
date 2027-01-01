#!/bin/sh
# From the repository root. This image is independent of the kitchen.
set -eu
out=${1:-out/first-paw.elf}
mkdir -p "$(dirname "$out")"
clang --target=riscv64-unknown-elf -march=rv64im_zicsr -mabi=lp64 -mcmodel=medany \
    -nostdlib -fuse-ld=lld -T rv64/link.ld rv64/protection/first_paw.S -o "$out"
