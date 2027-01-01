#!/bin/sh
# Offline tests. Python 3 reads the CLI's JSON and raw bytes, not MEOW instructions.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d "${TMPDIR:-/tmp}/meow-cli.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
sh vm/test-vm.sh
TMPDIR="$work" ./build.sh "$work/meow"
python3 -B tests/cli.py "$work"
python3 -B tests/grammar.py "$work/meow"
sh furth/test.sh "$work/meow"
python3 -B tests/adopt/test.py "$work/meow" "$work"
sh hairball/test.sh "$work/meow" "$PWD/MEOW/julia.meow"
sh tools/inspector/test.sh "$work/meow" "$PWD/MEOW/julia.meow"
./meow-build MEOW/julia.meow -o "$work/julia"
(cd "$work" && env -i ./julia > boot)
cmp MEOW/boot.txt "$work/boot"
echo 'PASS standalone Julia boot'
"$work/meow" -a tests/keys.masm > "$work/keys.meow"
printf '104\n105\n-1\n' > "$work/keys.expected"
printf hi | "$work/meow" "$work/keys.meow" > "$work/keys.out"
cmp "$work/keys.expected" "$work/keys.out"
printf 'sys14\nsay\nret\n' > "$work/empty.masm"
"$work/meow" -a "$work/empty.masm" > "$work/empty.meow"
"$work/meow" "$work/empty.meow" < /dev/null | grep -Fx -- -1
echo 'PASS hosted keys'
# Workload names are not probe helpers: sys40/sys41 mean nothing to a probe,
# so both probe compilers refuse them rather than reading probe sys40/41.
for name in bytes give; do
    printf 'num 1\n%s\nret\n' "$name" > "$work/probe-$name.masm"
    "$work/meow" -a "$work/probe-$name.masm" > "$work/probe-$name.meow"
    for backend in llvm bpf; do
        if "$work/meow" "$backend" "$work/probe-$name.meow" > /dev/null 2>&1; then
            echo "probe $backend accepted $name" >&2; exit 1
        fi
    done
done
echo 'PASS bytes and give refused in probes'
for p in wait resume; do
    "$work/meow" llvm "probes/$p.meow" > "$work/$p.ll"
    for opt in 0 2; do
        clang -O"$opt" -Wall -Wextra -Werror -Wno-override-module llvm/replay.c "$work/$p.ll" -o "$work/probe"
        "$work/probe" "$p" < tests/julia.tsv
    done
done
