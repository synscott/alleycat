#!/bin/sh
# Run from the MEOW repository root. No WASI, browser or npm packages.
set -eu
src=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
ld=${WASM_LD:-wasm-ld}
if ! command -v "$ld" >/dev/null && [ -z "${WASM_LD:-}" ]; then
    host=$(rustc -vV | sed -n 's/^host: //p')
    ld="$(rustc --print sysroot)/lib/rustlib/$host/bin/gcc-ld/wasm-ld"
fi
./build.sh "$work/meow"
for p in resume wait; do
    "$work/meow" llvm "probes/$p.meow" > "$work/$p.ll"
    clang --target=wasm32-unknown-unknown -Wno-override-module -O2 -c "$work/$p.ll" -o "$work/$p.o"
    "$ld" --no-entry --strip-all --export=purrf_probe --export-memory --import-undefined \
        "$work/$p.o" -o "$work/$p.wasm"
    node "$src/replay.mjs" "$work/$p.wasm" "$p" tests/julia.tsv
    if [ -n "${1:-}" ]; then cp "$work/$p.wasm" "$1/$p.wasm"; fi
done
