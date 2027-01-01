#!/bin/sh
# Splice this MEOW recipe into Julia in place of the normal main epilogue.
set -eu
sed -n '1,/^call 30$/{ /^call 30$/!p; }' MEOW/julia.masm
cat MEOW/reconstitute.masm
sed -n '/^# create(name/,$p' MEOW/julia.masm
