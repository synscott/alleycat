#!/bin/sh
set -eu
image=${1:-out/julia.elf}
if [ "$#" -eq 2 ]; then set -- -initrd "$2"; else set --; fi
exec qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none -display none \
    -monitor none -serial stdio -nic none -kernel "$image" "$@"
