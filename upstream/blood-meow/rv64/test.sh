#!/bin/sh
set -eu
work=$(mktemp -d)
# A failed grep or a panicked guest says nothing by itself, so show what the
# last guest printed before the files go.
finish() {
    rc=$?
    if [ "$rc" != 0 ]; then
        echo "rv64/test.sh stopped with status $rc. The last guest's output ends:" >&2
        if [ -f "$work/serial" ]; then tail -n 20 "$work/serial" >&2; fi
    fi
    rm -r "$work"
    exit "$rc"
}
trap finish EXIT
python3 -B rv64/test_frames.py
./build.sh "$work/meow"
for opt in -O0 -O2; do
    sh rv64/build.sh MEOW/julia.meow "$work/julia.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/julia.elf" > "$work/serial"
    python3 rv64/check.py "$work/serial" MEOW/boot.txt tests/julia.tsv
done

# Control: change the cancelled PID in MEOW, never the runtime.
sed '/^call 30$/i drop\nnum 3' MEOW/julia.masm > "$work/other.masm"
"$work/meow" -a "$work/other.masm" > "$work/other.meow"
"$work/meow" "$work/other.meow" > "$work/expected"
sh rv64/build.sh "$work/other.meow" "$work/other.elf"
timeout 10 sh rv64/boot.sh "$work/other.elf" > "$work/serial"
grep -Fx 'killed 3' "$work/serial"
grep -Fx '[4] vacuum  WHIRRR' "$work/serial"
sed -e 's/^cancel\t4$/cancel\t3/' -e 's/^resume\t3$/resume\t4/' \
    -e 's/^fault\t3$/done\t4/' tests/julia.tsv > "$work/other.tsv"
python3 rv64/check.py "$work/serial" "$work/expected" "$work/other.tsv"
sh rv64/build.sh MEOW/julia.meow "$work/julia.bin"
timeout 10 sh rv64/boot.sh "$work/julia.bin" > "$work/serial"
python3 rv64/check.py "$work/serial" MEOW/boot.txt tests/julia.tsv

# One unchanged kitchen. Pass raw, case-sensitive files as the initrd.
sh rv64/kitchen.sh "$work/kitchen.bin"
sh rv64/test_bytes.sh "$work"
cartridge() {
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$1" > "$work/serial"
    python3 rv64/check.py "$work/serial" "$2" "$3"
}
cartridge MEOW/julia.meow MEOW/boot.txt tests/julia.tsv
cartridge "$work/other.meow" "$work/expected" "$work/other.tsv"
# Repacking both tables must not change the trace. An unrelated vector in
# the old queue slot must not manufacture an enqueue or cancel for PID 42.
sed -E 's/^(save|global) 1$/\1 5/; s/^(save|global) 2$/\1 6/' MEOW/julia.masm > "$work/moved.masm"
"$work/meow" -a "$work/moved.masm" > "$work/moved.meow"
printf 'vector\nsave 2\nglobal 2\nnum 42\nappend\nglobal 2\nnum 42\nremove\nret\n' > "$work/scratch.masm"
"$work/meow" -a "$work/scratch.masm" > "$work/scratch.meow"
for file in moved scratch; do
    sh rv64/build.sh "$work/$file.meow" "$work/$file.bin"
    timeout 10 sh rv64/boot.sh "$work/$file.bin" > "$work/aot"
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/$file.meow" > "$work/raw"
    for capture in "$work/aot" "$work/raw"; do
        if [ "$file" = moved ]; then
            python3 rv64/check.py "$capture" MEOW/boot.txt tests/julia.tsv
        else
            test ! -s "$capture"
        fi
    done
done
sh rv64/stock.sh > "$work/stock.masm"
"$work/meow" -a "$work/stock.masm" > "$work/stock.meow"
"$work/meow" "$work/stock.meow" > "$work/stock.boot"
cp tests/julia.tsv "$work/stock.tsv"
printf 'enqueue\t4\nresume\t4\ndone\t4\n' >> "$work/stock.tsv"
cartridge "$work/stock.meow" "$work/stock.boot" "$work/stock.tsv"
grep -Fx '[4] vacuum  WHIRRR' "$work/serial"

# Keys from the UART: the same cartridge, compiled ahead of time and loaded.
"$work/meow" -a tests/keys.masm > "$work/keys.meow"
printf '104\n105\n-1\n' > "$work/keys.expected"
sh rv64/build.sh "$work/keys.meow" "$work/keys.bin"
printf hi | timeout 10 sh rv64/boot.sh "$work/keys.bin" > "$work/serial"
cmp "$work/keys.expected" "$work/serial"
printf hi | timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/keys.meow" > "$work/serial"
cmp "$work/keys.expected" "$work/serial"

# A prompt written in MEOW. Nap counts and uptime depend on the host's typing
# speed, so only those become N. 20 crashes need more than 16 report slots.
"$work/meow" -a MEOW/curiosity.masm > "$work/curiosity.meow"
cmp "$work/curiosity.meow" MEOW/curiosity.meow
sh rv64/build.sh MEOW/curiosity.meow "$work/curiosity.elf"
for boot in "$work/kitchen.bin MEOW/curiosity.meow" "$work/curiosity.elf"; do
    timeout 60 sh rv64/boot.sh $boot < tests/curiosity.keys > "$work/raw"
    sed -E '/^@clock/,$d; s/(naps|up) [0-9]+/\1 N/' "$work/raw" > "$work/serial"
    cmp tests/curiosity.expected "$work/serial"
    crashes=$(yes "$(printf 'start mochi\ncrash mochi')" | head -n 40)
    printf '%s\nreport\nquit\n' "$crashes" | timeout 60 sh rv64/boot.sh $boot > "$work/serial"
    grep -Fxq 'everyone else is fine. crash report 20' "$work/serial"
    # It keeps the last eight.
    grep -Ec '^[0-9]+ mochi: line' "$work/serial" | grep -Fxq 8
    grep -q '^13 mochi: line' "$work/serial"
    # Every pat gets one whole answer on a real keyboard, and the prompt is
    # still there after. Seconds pass while we type, so when a cat wears out
    # here is not ours to say: pet_naps.py below checks that on its own clock.
    # A key that is already waiting refills nothing, so if the host types
    # faster than the shell reads, all of this has to fit in the kitchen's
    # shared million. 600 pats take about 920,000; 700 do not fit.
    rc=0
    { echo 'start mochi'; yes 'pet mochi' | head -n 600; echo cats; echo quit; } |
        timeout 60 sh rv64/boot.sh $boot > "$work/serial" || rc=$?
    python3 -B rv64/pet_naps.py --replies "$work/serial" 600 "$rc"
done

# A panic is not a hung guest, a QEMU launch error or an ordinary exit.
for bad in 'mew' 'MEOW MEOW meow' 'mEOW meow' 'meow meow' 'MEOW meoW'; do
    printf '%s\n' "$bad" > "$work/bad.meow"
    rc=0
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/bad.meow" > "$work/serial" || rc=$?
    test "$rc" = 1
    # `meow meow` runs (num 0) before falling off the end, so its stack differs.
    sed -n '1,2p;$p' "$work/serial" > "$work/head"
    printf '!\n@fond:runtime\n@stack:0%s\n' "$(test "$bad" = 'meow meow' && echo :0)" |
        cmp - "$work/head"
    grep -q '^@task\*:0:0:' "$work/serial"
done

# The unused call must fail during decode, before the first say.
for call in sys15 sys22; do
    printf 'num 7\nsay\n%s\nret\n' "$call" > "$work/hole.masm"
    "$work/meow" -a "$work/hole.masm" > "$work/hole.meow"
    rc=0
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/hole.meow" > "$work/serial" || rc=$?
    test "$rc" = 1
    test "$(head -n 1 "$work/serial")" = '!'
    if sh rv64/build.sh "$work/hole.meow" "$work/hole.elf" 2>"$work/hole.err"; then
        echo "AOT accepted $call" >&2; exit 1
    fi
done

# Virtual time advances on guest instructions and jumps to the timer on WFI.
# No dependence on runner scheduling for these short deadline tests.
timed_boot() {
    timeout 10 qemu-system-riscv64 -machine virt -smp 1 -m 128M -bios none \
        -icount shift=0,sleep=off -display none -monitor none -serial stdio \
        -nic none -kernel "$@" > "$work/serial"
}
"$work/meow" -a MEOW/clock.masm > "$work/clock.meow"
cmp "$work/clock.meow" MEOW/clock.meow
timed_boot "$work/kitchen.bin" -initrd MEOW/clock.meow
python3 rv64/check_clock.py "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh MEOW/clock.meow "$work/clock.elf" "$opt"
    timed_boot "$work/clock.elf"
    python3 rv64/check_clock.py "$work/serial"
done
# A cat polling for a key, with no key coming, while three cats sleep.
"$work/meow" -a tests/keywait.masm > "$work/keywait.meow"
timed_boot "$work/kitchen.bin" -initrd "$work/keywait.meow" < /dev/null
python3 rv64/check_keywait.py "$work/serial"
sh rv64/build.sh "$work/keywait.meow" "$work/keywait.elf"
timed_boot "$work/keywait.elf" < /dev/null
python3 rv64/check_keywait.py "$work/serial"
# A real exception: illegal instruction (mcause 2). mtval holds the
# instruction bits, 0xc0001073 for `unimp`.
clang --target=riscv64-unknown-elf -march=rv64im -mabi=lp64 -mcmodel=medany \
    -O2 -ffreestanding -Wall -Wextra -Werror -nostdlib -T rv64/link.ld \
    -fuse-ld=lld rv64/entry.S rv64/board.c rv64/runtime.c rv64/trap_test.c \
    -o "$work/trap.elf"
rc=0
timeout 10 sh rv64/boot.sh "$work/trap.elf" > "$work/serial" || rc=$?
test "$rc" = 1
sed -n 2p "$work/serial" | grep -Eqx '@fond:trap:2:[0-9]+:3221229683'
# A crash in a child ends the child only (#20): the root keeps its 7 and goes
# on. The kitchen and the compiled image must say exactly what the hosted VM says.
"$work/meow" -a tests/child-crash.masm > "$work/child.meow"
"$work/meow" "$work/child.meow" > "$work/child.expected"
grep -Fx 'still here' "$work/child.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/child.meow" > "$work/serial"
cmp "$work/child.expected" "$work/serial"
sh rv64/build.sh "$work/child.meow" "$work/child.elf"
timeout 10 sh rv64/boot.sh "$work/child.elf" > "$work/serial"
cmp "$work/child.expected" "$work/serial"
# sys4: a waiting key wins at once, no key waits out the deadline, and a key
# typed during the wait ends it early. The last needs real time, not icount.
"$work/meow" -a tests/wake-on-key.masm > "$work/wake.meow"
sh rv64/build.sh "$work/wake.meow" "$work/wake.elf"
# Every idle (@9:0) is closed by a wake (@8:0) before the next one starts.
first3() {
    head -n 3 "$work/serial" | tr '\n' ' ' | grep -qx -- "$1"
    grep -o '^@[89]:0:' "$work/serial" | tr -d '\n' | grep -qx -- '\(@9:0:@8:0:\)\{2\}'
}
woken() {
    timed_boot "$@" < /dev/null; first3 '-1 -1 1 '
    printf k | timed_boot "$@"; first3 '107 -1 1 '
}
woken "$work/kitchen.bin" -initrd "$work/wake.meow"
woken "$work/wake.elf"
# Only the two real-time boots announce the start of a UART wait.
MEOW_TEST_KEYWAIT=1 sh rv64/kitchen.sh "$work/cue.bin"
MEOW_TEST_KEYWAIT=1 sh rv64/build.sh "$work/wake.meow" "$work/cue.elf"
mid_wait() {
    timeout -k 2 10 python3 -u rv64/type_key.py "$@" > "$work/serial"
    first3 '-1 107 0 '
}
mid_wait "$work/cue.bin" "$work/wake.meow"
mid_wait "$work/cue.elf"
echo "PASS wake-on-key: waiting key, deadline, and a key mid-wait on both paths"
# Mail between isolated workers: delivered, full, stale after a restart.
"$work/meow" -a tests/mail.masm > "$work/mail.meow"
printf '%s\n' 1 1 -1 0 1 0 -1 0 0 1 1 8 0 0 > "$work/mail.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/mail.meow" > "$work/serial"
cmp "$work/mail.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/mail.meow" "$work/mail.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/mail.elf" > "$work/serial"
    cmp "$work/mail.expected" "$work/serial"
done
# Send rights: a post reaches only the caller's own grant, a new life has none,
# and an endpoint copied as a plain integer names nothing.
"$work/meow" -a tests/mail-rights.masm > "$work/rights.meow"
printf '%s\n' 1 1 1 0 -1 0 0 1 5 0 0 0 -1 1 0 0 > "$work/rights.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/rights.meow" > "$work/serial"
cmp "$work/rights.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/rights.meow" "$work/rights.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/rights.elf" > "$work/serial"
    cmp "$work/rights.expected" "$work/serial"
done
# A word each way through one turn, and every mismatch as a checked fault.
"$work/meow" -a tests/value-yield.masm > "$work/value.meow"
printf '%s\n' 5 2 0 7 0 0 99 0 99 5 2 0 -1 0 -1 -1 > "$work/value.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/value.meow" > "$work/serial"
cmp "$work/value.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/value.meow" "$work/value.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/value.elf" > "$work/serial"
    cmp "$work/value.expected" "$work/serial"
done
echo "PASS value yield: a 0 reply, both mismatches, on the kitchen and AOT"
# Byte buffers: the hosted VM is the reference for the kitchen and AOT.
"$work/meow" -a tests/buffers.masm > "$work/buffers.meow"
"$work/meow" "$work/buffers.meow" > "$work/buffers.expected"
printf '%s\n' 4 0 255 7 \
    -1 'line 65 (get): list index out of range' \
    -1 'line 72 (get): list index out of range' \
    -1 'line 78 (put): expected byte' \
    -1 'line 86 (put): expected byte' \
    -1 'line 90 (bytes): expected size in 1..1024' \
    -1 'line 94 (bytes): expected size in 1..1024' \
    -1 'line 99 (append): byte buffer has a fixed size' \
    -1 'line 104 (delete): byte buffer has a fixed size' 0 |
    cmp - "$work/buffers.expected"
# Four per pool: the root's fifth faults in a fiber sharing her pool; a
# worker gets four fresh ones of her own and leaves the root's alone.
"$work/meow" -a tests/buffers-pool.masm > "$work/pool.meow"
printf '%s\n' -1 'line 32 (bytes): out of byte buffers' 9 \
    -1 'line 54 (bytes): out of byte buffers' 0 > "$work/pool.expected"
# Payload 0 is still a handle: as a sys19 holder it stops the root.
"$work/meow" -a tests/buffers-holder.masm > "$work/holder.meow"
printf '@fond:runtime\n@line:8\n' > "$work/holder.expected"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/buffers.meow" "$work/buffers.elf" "$opt"
    sh rv64/build.sh "$work/pool.meow" "$work/pool.elf" "$opt"
    sh rv64/build.sh "$work/holder.meow" "$work/holder.elf" "$opt"
    for boot in "$work/kitchen.bin $work/buffers.meow" "$work/buffers.elf"; do
        timeout 10 sh rv64/boot.sh $boot > "$work/serial"
        cmp "$work/buffers.expected" "$work/serial"
    done
    for boot in "$work/kitchen.bin $work/pool.meow" "$work/pool.elf"; do
        timeout 10 sh rv64/boot.sh $boot > "$work/serial"
        cmp "$work/pool.expected" "$work/serial"
    done
    for boot in "$work/kitchen.bin $work/holder.meow" "$work/holder.elf"; do
        rc=0
        timeout 10 sh rv64/boot.sh $boot > "$work/serial" || rc=$?
        test "$rc" = 1
        sed -n 2,3p "$work/serial" | cmp "$work/holder.expected" -
    done
done
# One worker twice in a row: her second life gets a reset, zeroed pool.
"$work/meow" -a tests/buffers-reuse.masm > "$work/reuse-bytes.meow"
printf '%s\n' 0 0 0 0 > "$work/reuse-bytes.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/reuse-bytes.meow" > "$work/serial"
cmp "$work/reuse-bytes.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/reuse-bytes.meow" "$work/reuse-bytes.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/reuse-bytes.elf" > "$work/serial"
    cmp "$work/reuse-bytes.expected" "$work/serial"
done
echo "PASS byte buffers: hosted, kitchen and AOT agree; pools, isolation and handle 0"
# give: a copied span, every refusal as -2, a stale handle, and a root-only call.
# She must print the original 255 although the root overwrote it after the give.
"$work/meow" -a tests/give.masm > "$work/give.meow"
python3 -c 'import sys; sys.stdout.buffer.write(b"2\n" + b"-2\n" * 6 + b"3\n-2\n42\n" + bytes([255] + list(range(41))) + b"\n7\n2\n-2\n0\n99\n0\n2\n-2\n4\n0\n-2\n-1\nline 243 (give): only the root may give\n")' > "$work/give.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/give.meow" > "$work/serial"
cmp "$work/give.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/give.meow" "$work/give.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/give.elf" > "$work/serial"
    cmp "$work/give.expected" "$work/serial"
done
# A cut worker with all four slots free: the wait check refuses, not the pool.
"$work/meow" -a tests/give-cut.masm > "$work/give-cut.meow"
printf '%s\n' 2 3 -2 2 4 0 > "$work/give-cut.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/give-cut.meow" > "$work/serial"
cmp "$work/give-cut.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/give-cut.meow" "$work/give-cut.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/give-cut.elf" > "$work/serial"
    cmp "$work/give-cut.expected" "$work/serial"
done
# The hosted VM has no sys20/sys21, so it refuses give like other RV64 calls.
printf 'num 0\nnum 0\nnum 0\nnum 0\ngive\nret\n' > "$work/give-host.masm"
"$work/meow" -a "$work/give-host.masm" > "$work/give-host.meow"
"$work/meow" "$work/give-host.meow" 2>&1 | grep -q 'unsupported system instruction'
echo "PASS give: copy, refusals, stale handle and root-only on the kitchen and AOT"
# Adopted libraries are ordinary MEOW once assembled. bytes.match needs sys35, so it's tested here.
"$work/meow" -a tests/adopt/main.masm > "$work/adopt.meow"
printf '%s\n' 6 30 10 0 > "$work/adopt.expected"
"$work/meow" -a tests/adopt/match.masm MEOW/lib > "$work/match.meow"
printf '%s\n' 1 0 0 1 65535 65535 -1 'line 235 (fail): below 0' 1 -1 \
    'line 214 (get): list index out of range' > "$work/match.expected"
for cat in adopt match; do
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/$cat.meow" > "$work/serial"
    cmp "$work/$cat.expected" "$work/serial"
    for opt in -O0 -O2; do
        sh rv64/build.sh "$work/$cat.meow" "$work/$cat.elf" "$opt"
        timeout 10 sh rv64/boot.sh "$work/$cat.elf" > "$work/serial"
        cmp "$work/$cat.expected" "$work/serial"
    done
done
echo "PASS adopt: libraries on the kitchen and AOT; bytes.match finds a name inside a sector"
# Preemption at instruction boundaries: cut off 60 times, the sum still comes
# out, and a sys21 turn that was cut off still answers under status 2.
"$work/meow" -a tests/preempt.masm > "$work/preempt.meow"
printf '%s\n' 3 7 0 5050 0 59 3 2 9 11 0 3 2 5 22 3 -1 > "$work/preempt.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/preempt.meow" > "$work/serial"
cmp "$work/preempt.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/preempt.meow" "$work/preempt.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/preempt.elf" > "$work/serial"
    cmp "$work/preempt.expected" "$work/serial"
done
echo "PASS preemption: 5050 through 60 cut-offs, a cut just before sys20, fuel still ends a spinner, on the kitchen and AOT"
clang -std=c11 -O2 -Wall -Wextra -Werror rv64/test_mail.c -o "$work/test_mail"
timeout 5 "$work/test_mail"
echo "PASS mail: delivered, full, stale and by send right on the kitchen and AOT"
# Six hundred random mailbox histories against a model, on the host build of the
# kitchen. The shortest failure it found is a recipe, run on both RV64 paths.
clang -std=c11 -O2 -Wall -Wextra -Werror rv64/host_kitchen.c -o "$work/host_kitchen"
timeout 120 python3 -B tests/grammar.py "$work/meow" "$work/host_kitchen"
sh furth/test.sh "$work/meow" "$work/host_kitchen"
timeout 120 python3 -B rv64/mail_lives.py "$work/host_kitchen"
timeout 120 python3 -B rv64/talk_lives.py "$work/host_kitchen"
timeout 120 python3 -B rv64/buffer_lives.py "$work/host_kitchen"
timeout 120 python3 -B rv64/slice_lives.py "$work/host_kitchen"
timeout 120 python3 -B rv64/pet_naps.py "$work/host_kitchen" MEOW/curiosity.meow
timeout 240 python3 -B rv64/shell_lives.py "$work/host_kitchen" MEOW/curiosity.masm MEOW/curiosity.meow
"$work/meow" -a tests/mail-old-address.masm > "$work/old-address.meow"
printf '%s\n' -1 0 > "$work/old-address.expected"
"$work/host_kitchen" "$work/old-address.meow" | cmp "$work/old-address.expected" -
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/old-address.meow" > "$work/serial"
cmp "$work/old-address.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/old-address.meow" "$work/old-address.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/old-address.elf" > "$work/serial"
    cmp "$work/old-address.expected" "$work/serial"
done
# Test storage lifetime independently of guest slot reuse, then the public ABI.
clang -std=c11 -O2 -Wall -Wextra -Werror rv64/test_fond.c -o "$work/test_fond"
timeout 5 "$work/test_fond"
clang -std=c11 -O2 -Wall -Wextra -Werror rv64/test_clock.c -o "$work/test_clock"
timeout 5 "$work/test_clock"
"$work/meow" -a tests/retained.masm > "$work/retained.meow"
message='line 47 (drop): pop from empty list'
printf '%s\n' -1 -1 1 1 2 1 2 1 "$message" 1 2 1 "$message" 1 1 2 0 > "$work/retained.expected"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/retained.meow" > "$work/serial"
cmp "$work/retained.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/retained.meow" "$work/retained.elf" "$opt"
    timeout 10 sh rv64/boot.sh "$work/retained.elf" > "$work/serial"
    cmp "$work/retained.expected" "$work/serial"
done
# Retirement: 40 crashes through 16 records in one boot, keeping fault 1.
# Then the root reads a message it retired, which must stop it at that line.
"$work/meow" -a tests/retire.masm > "$work/retire.meow"
printf '%s\n' "line 59 (drop): pop from empty list" 0 \
    "line 59 (drop): pop from empty list" 40 > "$work/retire.expected"
printf '!\n@fond:runtime\n@line:54\n' >> "$work/retire.expected"
retired() {
    rc=0
    timeout 10 sh rv64/boot.sh "$@" > "$work/serial" || rc=$?
    test "$rc" = 1
    head -n 7 "$work/serial" | cmp "$work/retire.expected" -
}
retired "$work/kitchen.bin" "$work/retire.meow"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/retire.meow" "$work/retire.elf" "$opt"
    retired "$work/retire.elf"
done
# Isolated workers: both machines must report the same retained fault,
# surviving sibling state, pool limits and exact isolation failures.
overflow='line 85 (vector): out of collections'
printf '%s\n' 1 1 1 41 -1 "$overflow" 42 0 1 43 0 73 -1 \
    'line 65 (vector): out of collections' 73 "$overflow" 1 2 1 > "$work/shed.expected"
printf '%s\n' \
    -1 'line 28 (global): isolated worker cannot access globals' \
    -1 'line 31 (save): isolated worker cannot access globals' \
    -1 'line 36 (fiber): isolated worker cannot spawn' \
    -1 'line 39 (resume): isolated worker cannot resume' \
    -1 'line 44 (sys2): only the root may spawn an isolated worker' 73 > "$work/shed-isolation.expected"
printf '%s\n' \
    -1 'line 25 (resume): only the root may control an isolated worker' \
    -1 'line 31 (sys7): only the root may control an isolated worker' 57 0 > "$work/shed-control.expected"
# Six parked siblings force FAULT -> DONE -> FAULT into the same slot.
# Each occupant starts empty and fills all 16 private collection slots.
underflow='line 63 (drop): pop from empty list'
printf '%s\n' 0 -1 "$underflow" 1 7 1 0 0 0 -1 "$underflow" 3 7 2 > "$work/shed-reuse.expected"
printf '%s\n' 0 0 0 -1 'line 32 (sys7): expected inactive live fiber' 57 0 > "$work/shed-stale.expected"
printf '%s\n' 2048 7 > "$work/endurance.expected"
for name in shed shed-isolation shed-control shed-reuse shed-stale endurance; do
    "$work/meow" -a "tests/$name.masm" > "$work/$name.meow"
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/$name.meow" > "$work/serial"
    cmp "$work/$name.expected" "$work/serial"
    sh rv64/build.sh "$work/$name.meow" "$work/$name.elf"
    timeout 10 sh rv64/boot.sh "$work/$name.elf" > "$work/serial"
    cmp "$work/$name.expected" "$work/serial"
done
# The root cannot pass a shared object as an isolated worker's argument.
printf 'num 1\nvector\nsys2\ndrop\nret\nlabel 1\nret\n' > "$work/shed-arg.masm"
"$work/meow" -a "$work/shed-arg.masm" > "$work/shed-arg.meow"
sh rv64/build.sh "$work/shed-arg.meow" "$work/shed-arg.elf"
printf '@fond:runtime\n@line:3\n' > "$work/shed-arg.expected"
check_shed_arg() {
    rc=0
    timeout 10 sh rv64/boot.sh "$@" > "$work/serial" || rc=$?
    test "$rc" = 1
    sed -n '2,3p' "$work/serial" | cmp - "$work/shed-arg.expected"
}
check_shed_arg "$work/kitchen.bin" "$work/shed-arg.meow"
check_shed_arg "$work/shed-arg.elf"
# Arithmetic on text is checked in the compiled image too.
"$work/meow" -a tests/child-add.masm > "$work/add.meow"
timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/add.meow" > "$work/add.expected"
printf '%s\n' -1 'line 15 (add): integer out of range' 7 'still here' | cmp - "$work/add.expected"
sh rv64/build.sh "$work/add.meow" "$work/add.elf"
timeout 10 sh rv64/boot.sh "$work/add.elf" > "$work/serial"
cmp "$work/add.expected" "$work/serial"
# A parent with no room for the result faults at its own resume.
# A fault and an explicit fail take different routes, so both are checked.
printf '@fond:runtime\n@line:37\n' > "$work/full.fond"
for name in full-parent full-fail; do
    "$work/meow" -a "tests/$name.masm" > "$work/$name.meow"
    sh rv64/build.sh "$work/$name.meow" "$work/$name.elf"
    for boot in "$work/kitchen.bin $work/$name.meow" "$work/$name.elf"; do
        rc=0
        timeout 10 sh rv64/boot.sh $boot > "$work/serial" || rc=$?
        test "$rc" = 1
        sed -n 2,3p "$work/serial" | cmp "$work/full.fond" -
    done
done
# A full parent can still resume a child that yields, and a full parent that
# isn't the root takes the fault itself.
"$work/meow" -a tests/full-yield.masm > "$work/yield.meow"
printf '%s\n' 1 7 'still here' > "$work/yield.expected"
"$work/meow" -a tests/full-nested.masm > "$work/nested.meow"
printf '%s\n' -1 'line 48 (resume): stack full' 'still here' > "$work/nested.expected"
"$work/meow" -a tests/full-nested-fail.masm > "$work/nestedfail.meow"
cp "$work/nested.expected" "$work/nestedfail.expected"
printf '%s\n' 'line 53 (fail): oops' 'line 48 (resume): stack full' >> "$work/nestedfail.expected"
"$work/meow" -a tests/full-ret.masm > "$work/ret.meow"
printf '%s\n' 0 7 'still here' > "$work/ret.expected"
# Slot reuse and crash-record reservations (#20 step 3).
"$work/meow" -a tests/slot-reuse.masm > "$work/reuse.meow"
printf '%s\n' 0 0 -1 2 1 1 0 0 fresh 0 'still here' > "$work/reuse.expected"
"$work/meow" -a tests/reserved.masm > "$work/reserved.meow"
printf '%s\n' -1 'line 46 (fail): parent gives up' 'line 50 (fiber): out of tasks' 'line 46 (fail): parent gives up' 0 > "$work/reserved.expected"
for name in yield ret nested nestedfail reuse reserved; do
    timeout 10 sh rv64/boot.sh "$work/kitchen.bin" "$work/$name.meow" > "$work/serial"
    cmp "$work/$name.expected" "$work/serial"
    sh rv64/build.sh "$work/$name.meow" "$work/$name.elf"
    timeout 10 sh rv64/boot.sh "$work/$name.elf" > "$work/serial"
    cmp "$work/$name.expected" "$work/serial"
done
# Syne's first Nine Lives ritual (#20): a real underflow in PID 1, the
# supervisor keeps its 7, and PID 2 still wakes at its original deadline.
"$work/meow" -a tests/supervisor.masm > "$work/supervisor.meow"
timed_boot "$work/kitchen.bin" -initrd "$work/supervisor.meow"
python3 rv64/check_supervisor.py "$work/serial"
sh rv64/build.sh "$work/supervisor.meow" "$work/supervisor.elf"
timed_boot "$work/supervisor.elf"
python3 rv64/check_supervisor.py "$work/serial"

# Say on instruction 4096, refuse the next say before printing it; then
# exhaust a fresh life with a yield in it, without refilling on resume.
"$work/meow" -a tests/worker-fuel.masm > "$work/fuel.meow"
printf '%s\n' 42 -1 'line 31 (say): worker out of fuel' 1 -1 \
    'line 38 (jump): worker out of fuel' 7 > "$work/fuel.expected"
timed_boot "$work/kitchen.bin" -initrd "$work/fuel.meow"
cmp "$work/fuel.expected" "$work/serial"
for opt in -O0 -O2; do
    sh rv64/build.sh "$work/fuel.meow" "$work/fuel.elf" "$opt"
    timed_boot "$work/fuel.elf"
    cmp "$work/fuel.expected" "$work/serial"
done

# End a suspended life. The old handle misses whoever has her slot next.
"$work/meow" -a tests/end-life.masm > "$work/end.meow"
printf '%s\n' 1 1 0 0 1 0 parked done 0 -1 'line 74 (sys36): only the root may end a life' \
    'still here' > "$work/end.expected"
sh rv64/build.sh "$work/end.meow" "$work/end.elf"
for boot in "$work/kitchen.bin $work/end.meow" "$work/end.elf"; do
    timeout 10 sh rv64/boot.sh $boot > "$work/serial"
    diff -u "$work/end.expected" "$work/serial"
done

# Isolated instructions do not spend the kitchen's shared million.
"$work/meow" -a tests/worker-reserve.masm > "$work/reserve.meow"
timed_boot "$work/kitchen.bin" -initrd "$work/reserve.meow"
printf 'still here\n' | cmp - "$work/serial"

# The shared million is refilled by a real wait, and only that. The same work
# must stop the kitchen if every deadline has already passed. Her own fuel
# must run out at the same instruction either way: native has no shared limit.
printf '%s\n' 1 -1 'line 67 (jump): worker out of fuel' 'still here' > "$work/refill.expected"
sed 's/^sys10$/sys4\ndrop/' tests/refill.masm > "$work/refill-key.masm"
sed 's/line 67/line 68/' "$work/refill.expected" > "$work/refill-key.expected"
for wait in refill refill-key; do
    masm=$work/refill-key.masm
    if [ "$wait" = refill ]; then masm=tests/refill.masm; fi
    "$work/meow" -a "$masm" > "$work/$wait.meow"
    sed 's/^num 1000$/num 0/' "$masm" > "$work/$wait-none.masm"
    "$work/meow" -a "$work/$wait-none.masm" > "$work/$wait-none.meow"
    timed_boot "$work/kitchen.bin" -initrd "$work/$wait.meow" < /dev/null
    sed '/^@/d' "$work/serial" | cmp "$work/$wait.expected" -
    rc=0
    timed_boot "$work/kitchen.bin" -initrd "$work/$wait-none.meow" < /dev/null || rc=$?
    test "$rc" = 1
    test "$(sed -n 2p "$work/serial")" = '!'
    for file in "$wait" "$wait-none"; do
        sh rv64/build.sh "$work/$file.meow" "$work/$file.elf"
        timed_boot "$work/$file.elf" < /dev/null
        sed '/^@/d' "$work/serial" | cmp "$work/$wait.expected" -
    done
done
# A queued key answers sys4 at once. That is not a wait, whatever the deadline.
rc=0
printf 'aaaaaaaa' | timed_boot "$work/kitchen.bin" -initrd "$work/refill-key.meow" || rc=$?
test "$rc" = 1
test "$(sed -n 2p "$work/serial")" = '!'

# Change only the retry budget to decline. Separately, replace the underflow
# with an infinite loop: nine exhausted workers, same absolute deadline.
cp tests/nine-lives.masm "$work/restart.masm"
sed '25s/^num 9$/num 0/' tests/nine-lives.masm > "$work/decline.masm"
sed '/^unless 11$/{n;s/^drop$/label 12\njump 12/;}' tests/nine-lives.masm > "$work/worker-spin.masm"
for policy in restart decline worker-spin; do
    "$work/meow" -a "$work/$policy.masm" > "$work/$policy.meow"
    timed_boot "$work/kitchen.bin" -initrd "$work/$policy.meow"
    python3 rv64/check_supervisor.py "$work/serial" "$policy"
    sh rv64/build.sh "$work/$policy.meow" "$work/$policy.elf"
    timed_boot "$work/$policy.elf"
    python3 rv64/check_supervisor.py "$work/serial" "$policy"
done
# Ordinary fibers still consume the kitchen's shared, terminal budget.
"$work/meow" -a tests/child-spin.masm > "$work/spin.meow"
rc=0
timeout 30 sh rv64/boot.sh "$work/kitchen.bin" "$work/spin.meow" > "$work/serial" || rc=$?
test "$rc" = 1
printf '@fond:runtime\n@line:7\n' > "$work/spin.fond"
sed -n 2,3p "$work/serial" | cmp "$work/spin.fond" -
grep -q '^@task\*:1:' "$work/serial"
# One acknowledged alarm, then a runtime fault: the fond must not blame the
# alarm's leftover trap CSRs. sys10 consumes the deadline, so drop underflows.
printf 'sys8\nsys9\nnum 1000000\nadd\nsys10\ndrop\n' > "$work/stale.masm"
"$work/meow" -a "$work/stale.masm" > "$work/stale.meow"
rc=0
timed_boot "$work/kitchen.bin" -initrd "$work/stale.meow" || rc=$?
test "$rc" = 1
grep -Fx '@fond:runtime' "$work/serial"
grep -q '^@task\*:0:' "$work/serial"
# A stale deadline must not arm an interrupt or enter WFI.
printf 'sys8\nsys9\nsys10\nret\n' > "$work/past.masm"
"$work/meow" -a "$work/past.masm" > "$work/past.meow"
timed_boot "$work/kitchen.bin" -initrd "$work/past.meow"
printf '@clock:mtime:10000000\n' | cmp - "$work/serial"

sh rv64/test_overflow.sh "$work"

sh rv64/test_images.sh
