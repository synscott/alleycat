#!/bin/sh
# Requires Blood 0.0.29 and clang on PATH. No reference interpreter needed.
set -eu
here=$(dirname "$(realpath "$0")")
tmp=$(mktemp -d "${TMPDIR:-/tmp}/purrf-vm.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
echo 'Package { name: "demo", entry: "demo.main" }' > package.blood
cat > main.blood <<'BLOOD'
namespace demo
struct Trace { result:std.bytes.Bytes, events:str }
fn vm_print(mut trace:Trace,value:str) { trace.result.push_str(value) }
fn vm_emit(mut trace:Trace,value:u8) { trace.result.push_byte(value) }
fn vm_event(mut trace:Trace,event:str,pid:i64) needs { std.sys.Clock } {
    trace.events.push("$event:$pid ")
}
BLOOD
awk -f "$here/../parser/syscalls.awk" "$here/../parser/syscalls.tsv" >> main.blood
awk -v lang=blood -f "$here/../parser/grammar.awk" "$here/../parser/meow.grammar" >> main.blood
cat "$here/../parser/parser.blood" "$here/../parser/assembler.blood" "$here/vm.blood" >> main.blood
cat >> main.blood <<'BLOOD'
pub fn main() needs { std.sys.Clock, std.sys.Env, std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, Stray } {
    let args = std.os.args()
    let boot = args.len() > 0
    let src = if boot { std.sys.Fs.read_text(args[0])? } else { assemble([Recipe { name:"", path:"sample.masm", text:std.sys.Fs.read_text("sample.masm")?, adopts:[] }], false)? }
    let t = Trace { result:std.bytes.Bytes.new(), events:"" }
    let message = execute(parse(src)?,if boot { 1000000 } else { 100 },mut t)?
    std.sys.Stdio.write_out(t.result)?
    std.sys.Stdio.write_out(message)?
    if boot { std.sys.write_text("events", t.events)? }
}
BLOOD
blood build -o runme
./runme "$here/../MEOW/julia.meow" > out
cmp "$here/../MEOW/boot.txt" out
printf '%s' 'enqueue:1 enqueue:2 enqueue:3 enqueue:4 cancel:4 resume:1 yield:1 enqueue:1 resume:2 yield:2 enqueue:2 resume:3 fault:3 resume:1 yield:1 enqueue:1 resume:2 yield:2 enqueue:2 resume:1 yield:1 enqueue:1 resume:2 done:2 resume:1 done:1 ' > expected
cmp expected events
check_vm() {
    printf '%s\n' "$1" | tr ',' '\n' > sample.masm
    printf '%b' "$2" > expected
    ./runme > out
    diff -u expected out
}
check_vm vector,dup,dup,append,say '[[...]]\n'
check_vm 'map,dup,store 2,text "me",load 2,put,load 2,say' '{'"'"'me'"'"': {...}}\n'
check_vm 'num 2,num 2,add,say' '4\n'
check_vm 'text "🐈𐐷a",dup,size,say,num 1,get,say,text "",say' '3\n𐐷\n\n'
check_vm 'num 42,num 0,fiber,resume,say,say,ret,label 42,drop,drop' '-1\nline 10 (drop): pop from empty list\n'
check_vm 'num 1,num 2,sub,say,num 5,num 2,sub,say' '-1\n3\n'
check_vm 'map,dup,text "cat",num 7,put,dup,text "cat",get,say,dup,say,dup,text "cat",delete,size,say' '7\n{'"'"'cat'"'"': 7}\n0\n'
check_vm 'vector,dup,num 2,append,dup,num 0,num 5,put,dup,say,dup,num 0,delete,size,say' '[5]\n0\n'
check_vm 'num 1,num 5,fiber,dup,resume,say,dup,resume,say,resume,say,ret,label 1,call 2,say,ret,label 2,store 1,yield,load 1,ret' '1\n5\n0\n0\n'
check_vm 'num 1,num 33,fiber,resume,say,ret,label 1,num 2,num 0,fiber,resume,say,say,say,ret,label 2,text "oops",fail' '-1\nline 18 (fail): oops\n33\n0\n'
check_vm 'num 1,num 33,fiber,resume,say,say,ret,label 1,text "",fail' '-1\nline 10 (fail): \n'
check_vm 'map,dup,text "foo",num 1,put,map,dup,text "foo",num 1,put,eq,say' '1\n'
check_vm 'vector,dup,text "foo",append,vector,dup,text "foo",append,eq,say' '1\n'
check_vm vector,dup,dup,append,dup,dup,eq,say,dup,size,say '1\n1\n'
check_vm 'num 1,vector,dup,store 0,fiber,resume,say,load 0,say,ret,label 1,num 5,append,ret' '0\n[5]\n'
check_vm 'num 0,num 1,sub,text "abc",store 0,store 1,load 0,load 1,get,say' 'c\n'
check_vm 'label 1,jump 1' 'line 1: out of lives (instruction limit)'
check_vm 'num 2,num 7,fiber,resume,ret,label 2,jump 2' 'line 6: out of lives (instruction limit)'
# Each level holds the one below twice, so this one say would visit more than 2^12 values.
double='store 0,vector,dup,load 0,append,dup,load 0,append'
twelve=$double,$double,$double,$double,$double,$double,$double,$double,$double,$double,$double,$double
check_vm "vector,$twelve,say" 'line 98: out of lives (work limit)'
# Texts of different lengths cost nothing to compare, whichever comes first.
long=$(printf '%3000s' '' | tr ' ' a)
check_vm "text \"$long\",store 0,load 0,text \"b\",eq,say,load 0,text \"b\",eq,say" '0\n0\n'
check_vm "text \"$long\",store 0,text \"b\",load 0,eq,say,text \"b\",load 0,eq,say" '0\n0\n'
check_vm 'sys0' 'line 1: unsupported system instruction'
check_vm 'num 9223372036854775807,num 1,add' 'line 3 (add): integer overflow'
check_vm 'num 0,emit,num 255,sys38' '\0000\0377'
check_vm 'num 256,emit' 'line 2 (emit): expected byte'
check_vm 'num 0,num 1,sub,emit' 'line 4 (emit): expected byte'
check_vm 'text "a",emit' 'line 2 (emit): expected byte'
check_vm 'num 0,num 9223372036854775807,sub,num 1,sub,num 9223372036854775807,lt,say' '1\n'
check_vm 'num 2,num 2,sys39,say' '0\n'
check_vm 'vector,num 2,lt' 'line 3 (lt): expected integers'
echo 'PASS boot, 26 trace transitions and 30 VM cases'
