#!/bin/sh
# Called from rv64/test.sh with the assembler and the shared kitchen built.
set -eu
work=$1
base="$work/overflow"

# One explicit enqueue per iteration, no queue object or global layout.
for total in 256 257 1000; do
    cat > "$base.masm" <<EOF
num 0
store 0
label 1
load 0
num 1
add
dup
sys5
dup
store 0
num $total
eq
unless 1
text "completed "
show
load 0
say
ret
EOF
    if [ "$total" = 257 ]; then sed -i "1i sys8" "$base.masm"; fi
    "$work/meow" -a "$base.masm" > "$base.meow"
    sh rv64/build.sh "$base.meow" "$base.bin"
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$base.meow" > "$base.raw"
    timeout 10 sh rv64/boot.sh "$base.bin" > "$base.aot"

    python3 -B - "$base" "$total" <<'PY'
from pathlib import Path
import sys

sys.path.insert(0, "rv64")
from check import check

base, total = sys.argv[1], int(sys.argv[2])
boot = f"completed {total}\n".encode()
if total == 257:
    boot += b"@clock:mtime:10000000\n"
prefix = b"".join(f"enqueue\t{pid}\n".encode() for pid in range(1, 257))
for backend in ("raw", "aot"):
    data = Path(f"{base}.{backend}").read_bytes()
    if total > 256:
        trailer = f"@dropped:{total - 256}\n".encode()
        if not data.endswith(trailer):
            raise ValueError(f"{backend}: expected {trailer!r}, got tail {data[-32:]!r}")
        data = data[:-len(trailer)]
    check(data, boot, prefix)
    print(f"PASS {backend}: completed {total}, retained 1..256, dropped {total - 256}")
PY
done
