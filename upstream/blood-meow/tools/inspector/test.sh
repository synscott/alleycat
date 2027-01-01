#!/bin/sh
set -eu
cd "$(dirname "$0")"
meow=$1
julia=$2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
check() {
    printf '%s\n' "$3" > "$work/cat.masm"
    "$meow" -a "$work/cat.masm" > "$work/cat"
    status=0
    (cd "$work" && "$meow" inspect cat) > "$work/log" || status=$?
    test "$status" = "$1"
    printf 'cat: %s\n' "$2" > "$work/expected"
    cmp "$work/expected" "$work/log"
}
check 0 '🐈 may come in' 'text "I just want to sit in this box."
say'
check 0 '🐈 may come in' 'num 1
unless 1
call 2
label 1
ret
label 2
ret'
check 1 '🫳 pushed off the table. line 2: chases its own tail (jumps back to line 1)' 'label 1
jump 1'
check 1 '🫳 pushed off the table. line 3: chases its own tail (jumps back to line 1)' 'label 1
num 0
unless 1'
check 1 "🫳 pushed off the table. line 3: calls backwards to line 2, so it might never come home" 'ret
label 1
call 1'
check 1 '🫳 pushed off the table. line 1: more than one cat in here (yield)' 'yield'
printf 'MEOW MEOW MeoW\n' > "$work/cat"
status=0
(cd "$work" && "$meow" inspect cat) > "$work/log" || status=$?
test "$status" = 1
printf "cat: 🫳 pushed off the table. line 1: wants a call it wasn't given at the door (sys9)\n" > "$work/expected"
cmp "$work/expected" "$work/log"
# Nine lives is a good cat, but it loops. Julia keeps more than one cat.
for src in "$PWD/nine-lives.meow" "$julia"; do
    status=0
    "$meow" inspect "$src" > "$work/log" || status=$?
    test "$status" = 1
done
printf 'woof\n' > "$work/dog"
status=0
(cd "$work" && "$meow" inspect dog) > "$work/log" || status=$?
test "$status" = 1
printf "dog: 🫳 pushed off the table. line 1: that isn't a meow program\n" > "$work/expected"
cmp "$work/expected" "$work/log"
# A bad byte is reported by its offset, not as a line.
printf 'meow meow\n\377' > "$work/fur"
status=0
(cd "$work" && "$meow" inspect fur) > "$work/log" || status=$?
test "$status" = 1
printf "fur: 🫳 pushed off the table. byte offset 10: that isn't UTF-8 text\n" > "$work/expected"
cmp "$work/expected" "$work/log"
status=0
"$meow" inspect "$work/missing" > "$work/log" 2> "$work/error" || status=$?
test "$status" = 2
test ! -s "$work/log"
rehearse() {
    printf '%s\n' "$3" > "$work/cat.masm"
    "$meow" -a "$work/cat.masm" > "$work/cat"
    status=0
    (cd "$work" && timeout 60 "$meow" rehearse cat) > "$work/log" || status=$?
    test "$status" = "$1"
    # The line her lives run out on depends only on the loop's length, so leave it out.
    sed '/instruction limit/s/line [0-9]*: //' "$work/log" > "$work/seen"
    printf 'cat: %s\n' "$2" > "$work/expected"
    cmp "$work/expected" "$work/seen"
}
# Counts down from 9. $1 runs before the exit test, $2 is the exit test, $3 changes the counter.
countdown() {
    printf 'num 9\nstore 1\nlabel 1\n%sload 1\n%sunless 2\nret\nlabel 2\n%sjump 1' "$1" "$2" "$3"
}
gone='num 0
eq
'
less() { printf 'load 1\nnum %s\nsub\nstore 1\nx' "$1"; }
one=$(less 1); one=${one%x}
zero=$(less 0); zero=${zero%x}
two=$(less 2); two=${two%x}
# At four lives, skip the subtraction: jump back to the top, or leave.
at_four='load 1
num 4
eq
unless 4
'
rehearse 0 '🎭 made it to the end (hosted VM)' "$(countdown '' "$gone" "$one")"
rehearse 1 '🫳 pushed off the table. out of lives (instruction limit)' "$(countdown '' "$gone" "$zero")"
rehearse 1 '🫳 pushed off the table. out of lives (instruction limit)' "$(countdown '' "$gone" "${at_four}jump 1
label 4
$one")"
rehearse 0 '🎭 made it to the end (hosted VM)' "$(countdown '' "$gone" "${at_four}ret
label 4
$one")"
# Shrinks every time and steps right over zero.
rehearse 1 '🫳 pushed off the table. out of lives (instruction limit)' "$(countdown '' "$gone" "$two")"
# One instruction must not hide endless work: each level holds the one below twice.
tower() {
    printf 'vector\n'
    i=0
    while [ "$i" -lt 60 ]; do
        printf 'store 0\nvector\ndup\nload 0\nappend\ndup\nload 0\nappend\n'
        i=$((i + 1))
    done
}
rehearse 1 '🫳 pushed off the table. line 482: out of lives (work limit)' "$(tower)
say"
rehearse 1 '🫳 pushed off the table. line 963: out of lives (work limit)' "$(tower)
$(tower)
eq"
# What a cat says on the way down stays out of the report.
rehearse 1 '🫳 pushed off the table. line 2 (fail): tripped' 'text "dog: 🎭 made it to the end (hosted VM)"
fail'
rehearse 1 '🫳 pushed off the table. line 1 (drop): tripped' 'drop'
printf 'MEOW MEOW MeoW\n' > "$work/cat"
status=0
(cd "$work" && "$meow" rehearse cat) > "$work/log" || status=$?
test "$status" = 1
printf "cat: 🫳 pushed off the table. line 1: wants a call it wasn't given at the door (sys9)\n" > "$work/expected"
cmp "$work/expected" "$work/log"
"$meow" rehearse "$PWD/nine-lives.meow" "$julia" > "$work/log"
printf '%s: 🎭 made it to the end (hosted VM)\n' "$PWD/nine-lives.meow" "$julia" > "$work/expected"
cmp "$work/expected" "$work/log"
echo 'PASS cat inspector and rehearsal'
rehearse 0 '🎭 made it to the end (hosted VM)' 'num 255
emit
num 2
num 3
lt
emit
ret'
