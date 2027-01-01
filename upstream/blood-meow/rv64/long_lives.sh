#!/bin/sh
# Opt-in endurance run from the repo root. Each backend gets one whole boot.
set -eu
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
./build.sh "$work/meow"
"$work/meow" -a tests/long-lives.masm > "$work/long.meow"

check_boot() {
    timeout 90 qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none \
        -icount shift=0,sleep=off -display none -monitor none -serial stdio \
        -nic none -kernel "$@" > "$work/serial"
    python3 rv64/check_long_lives.py "$work/serial"
}

sh rv64/kitchen.sh "$work/kitchen.bin"
echo "Kitchen"
check_boot "$work/kitchen.bin" -initrd "$work/long.meow"
for opt in -O0 -O2; do
    echo "AOT $opt"
    sh rv64/build.sh "$work/long.meow" "$work/long.elf" "$opt"
    check_boot "$work/long.elf"
done
