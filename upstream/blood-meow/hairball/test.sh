#!/bin/sh
set -eu
cd "$(dirname "$0")"
meow=$1
julia=$2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$meow" -a hairball.masm > "$work/rule"
cmp hairball.meow "$work/rule"
for src in "$julia" hairball.meow; do
    "$meow" lint hairball.meow "$src" > "$work/log"
    test ! -s "$work/log"
done
check() {
    printf '%s\n' "$2" > "$work/input.masm"
    "$meow" -a "$work/input.masm" > "$work/input"
    status=0
    "$meow" lint hairball.meow "$work/input" > "$work/log" || status=$?
    if test "$1" = clean; then
        test "$status" = 0 && test ! -s "$work/log" || exit 1
    else
        test "$status" = 1
        printf 'line %s: HB001: yield on the root fiber does not suspend\n' "$1" > "$work/expected"
        cmp "$work/expected" "$work/log"
    fi
}
check 4 "$(cat bad.masm)"
check clean 'jump 1
yield
label 1
ret
yield'
check clean 'call 7
yield
label 7
call 7
ret'
check 2 'call 7
yield
ret
label 7
num 0
unless 8
call 7
label 8
ret'
check clean 'call 9
yield
label 9
text "oops"
fail'
check 3 'label 1

yield
jump 1'
spawn='num 6
num 0
fiber
resume
drop'
child='ret
label 6
yield
ret'
check clean "$spawn
$child"
check 10 "$spawn
num 0
unless 6
$child"
check clean ''
"$meow" -a bad.masm > "$work/rule"
cmp bad.meow "$work/rule"
printf 'not a meow\n' > "$work/malformed"
for src in "$work/malformed" "$work/missing"; do
    status=0
    "$meow" lint hairball.meow "$src" > "$work/log" 2> "$work/error" || status=$?
    test "$status" = 2
    test -s "$work/error"
    test ! -s "$work/log"
done
echo 'PASS Hairball HB001'
