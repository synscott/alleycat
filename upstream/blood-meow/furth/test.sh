#!/bin/sh
# usage: sh furth/test.sh MEOW [HOST_KITCHEN]   (from the repository root)
set -eu
meow=$1 kitchen=${2:-}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# Runs $work/p.fs everywhere and compares it with $work/want, written by hand.
same() {
    awk -f furth/furth.awk "$1" > "$work/p.masm"
    "$meow" -a "$work/p.masm" > "$work/p.meow"
    for run in "$meow" $kitchen; do
        "$run" "$work/p.meow" > "$work/got"
        diff "$work/want" "$work/got" || { echo "FAIL furth: $1 on $run" >&2; exit 1; }
    done
}
meows='meow meow meow meow meow meow meow meow meow '
printf '%s\n%s\n%s\n' "$meows" "$meows" "$meows" > "$work/want"
same furth/purr.fs

cat > "$work/p.fs" <<'FS'
\ Nested loops, both branches, both loop ends, and every stack word.
: box  2 0 do 5 3 do j . i . loop cr loop ;
: even?  ( n -- bit )  begin 2 - dup 2 < until 0 = ;
: say?  even? if ." even" else ." \ odd" then cr ;
: furth_1  ." not a label" cr ;
box  10 say?  7 say?  furth_1
3 4 over - . . cr   1 2 swap . . cr   6 dup + . 8 9 drop . cr
-5 . 0 7 - . 2 3 < . 3 2 < . 3 3 = . cr   72 emit 105 emit cr
9 8 do i . loop cr
FS
# A real tab beside a spelled-out one, and numbers JSON would refuse.
printf '." a\tb" ." a\\tb" cr\n007 . 000 . -007 . -0 . cr\n' >> "$work/p.fs"
cat > "$work/want" <<'WANT'
0 3 0 4 
1 3 1 4 
even
\ odd
not a label
1 3 
1 2 
12 8 
-5 -7 1 0 1 
Hi
8 
WANT
printf 'a\tba\\tb\n7 0 -7 0 \n' >> "$work/want"
same "$work/p.fs"

# Refused, with the line and a reason. Nothing else may pass for a refusal.
refuse() {
    printf "$1" > "$work/bad.fs"
    code=0; said=$(awk -f furth/furth.awk "$work/bad.fs" 2>&1 >/dev/null) || code=$?
    [ "$code" = 1 ] && [ "$said" = "furth: $2" ] || { echo "FAIL furth: '$1' gave $code '$said'" >&2; exit 1; }
}
refuse '1 .\nwoof\n' "line 2: I don't know woof"
refuse ': a 1 if ;\n' 'line 1: ; without a finished :'
refuse 'loop\n' 'line 1: no do to finish'
refuse ': a\n' 'line 1: unfinished : a'
refuse '1 if\n' 'line 1: unfinished if'
refuse 'i\n' 'line 1: i outside its loop'
refuse ': a ; : a ;\n' 'line 1: a is already a word'
refuse ': if ;\n' "line 1: if can't be renamed"
refuse '." meow\n' 'line 1: unfinished ."'
refuse ': a a ;\n' "line 1: I don't know a"
refuse '1 .\n." a\001b"\n' 'line 2: control character in text'
refuse '." a\000b"\n' 'line 1: control character in text'
refuse '." a\177b"\n' 'line 1: control character in text'
refuse '9223372036854775808\n' 'line 1: number too big'
echo "PASS furth: 27 meows, and $(grep -c '^refuse ' "$0") programs refused"
