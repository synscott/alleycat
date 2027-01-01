#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "$(blood --version)" in "blood 0.0.29 "*) ;; *) echo 'Requires Blood 0.0.29' >&2; exit 1;; esac
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
echo 'Package { name: "meow", entry: "meow.main" }' > "$work/package.blood"
echo 'namespace meow' > "$work/main.blood"
awk -f parser/syscalls.awk parser/syscalls.tsv >> "$work/main.blood"
awk -v lang=blood -f parser/grammar.awk parser/meow.grammar >> "$work/main.blood"
cat parser/parser.blood parser/assembler.blood vm/vm.blood bpf/bpf.blood purrf.blood llvm/llvm.blood hairball/hairball.blood tools/inspector/inspector.blood main.blood >> "$work/main.blood"
output=${1:-$PWD/meow}
case "$output" in /*) ;; *) output="$PWD/$output";; esac
cd "$work"
blood build -o "$output"
