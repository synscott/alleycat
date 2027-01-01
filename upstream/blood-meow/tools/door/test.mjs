// The page must answer exactly as `meow inspect` does.
// usage: node tools/door/test.mjs path/to/meow
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { runInNewContext } from "node:vm";

const here = import.meta.dirname, root = resolve(here,"../.."), meow = resolve(process.argv[2]);
const script = readFileSync(join(here,"index.html"),"utf8").match(/<script>([\s\S]*?)<\/script>/)[1];
const { inspect, decide, encode, CATS } = runInNewContext(script+"\n({inspect,decide,encode,CATS})",{TextDecoder,TextEncoder});

// What the door shows: the first problem decides, and only an unfinished line gets to wait.
for (const [source,head,note] of [
  ["","Nobody's at the door",""],
  ["meow","She's not finished yet","line 1: num needs a number after it."],
  ["MeOw\nMEOW","She's not finished yet","line 2: MEOW on its own needs a second word."],
  ["meow\nwoof","She's not finished yet","line 1: num needs a number after it."],
  ["woof\nmeow","Pushed off the table","line 1: that isn't a meow program."],
  ["MeOw MeOw\nmeow","Pushed off the table","line 1: that isn't a meow program."],
  ["mEOw meow\nmEOw meow\nmeow","Pushed off the table","line 2: that isn't a meow program."],
  ["mEOW meow\nmeow","She's not finished yet","line 2: num needs a number after it."],
  ["MeOw","She may come in",""],
  [CATS["a tail-chaser"],"Pushed off the table","line 4: chases its own tail (jumps back to line 1)."],
]) { const shown = decide(source); assert.deepEqual([shown.head,shown.note],[head,note],JSON.stringify(source)); }

const sources = Object.values(CATS);
for (const dir of ["MEOW","probes","hairball","tools/inspector"])
  for (const f of readdirSync(join(root,dir))) if (f.endsWith(".meow")) sources.push(readFileSync(join(root,dir,f),"utf8"));
sources.push("","\n\n","woof","meo","meoww","MeOw\r\n\r\nmeow","MeOw\u2028mEOW","MeOw\fmEOW","MeOw\vmEOW","MeOw\rMeOw","MeOw\u3000","\ufeffMeOw","MeOw 🐈",
  "meow "+"MEOW ".repeat(15),"meow mEOW "+"MEOW ".repeat(15),"meow MeOw "+"meow ".repeat(15),"meoW "+"MMMM",
  "meoW MEOW MEOW","meoW MEoW meOw","mEOw meow\nmEOw meow meow","MEOW MEOW","MEOW MEOW meow","MEOW MEOW meow meow",
  "MEOW MEOW meoW meow","MEOW MEOW MEOW MEOW","MEOW MEOW meow meoW","MEOW MEOW meoW meow meow");

// Small random programs: a few labels, so jumps both hit and miss.
let seed = 2027;
const roll = n => { // mulberry32
  let t = seed = seed+0x6D2B79F5|0;
  t = Math.imul(t^t>>>15,t|1);
  t ^= t+Math.imul(t^t>>>7,t|61);
  return ((t^t>>>14)>>>0)%n;
};
const ops = new Set();
for (let i=0;i<1500;i++) {
  const lines = [];
  for (let j=1+roll(6);j>0;j--) {
    const op = roll(4) ? roll(31) : 6+roll(4);
    ops.add(op);
    const d = op<15 ? [op] : [15,op-15];
    if (op===1) for (let k=roll(3);k>0;k--) d.push(roll(8),roll(16));
    else if (op<10) d.push(roll(3));
    if (!roll(12)) d.push(roll(16)); else if (!roll(16)) d.pop();
    lines.push(d.map(encode).join(" "));
  }
  sources.push(lines.join(roll(8) ? "\n" : "\r\n"));
}

assert.equal(ops.size,31,"every instruction gets a turn");

const work = mkdtempSync(join(tmpdir(),"door-"));
try {
  const names = sources.map((s,i)=>{ writeFileSync(join(work,"c"+i),s); return "c"+i; });
  const run = spawnSync(meow,["inspect",...names],{cwd:work,encoding:"utf8",maxBuffer:1<<24});
  assert.equal(run.stderr,"");
  const answers = run.stdout.trimEnd().split("\n");
  assert.equal(answers.length,sources.length);
  const seen = {in:0,out:0};
  sources.forEach((s,i)=>{
    const why = inspect(s);
    seen[why ? "out" : "in"]++;
    const shown = decide(s), line = why.match(/^line \d+: /)?.[0] ?? "";
    assert(shown.note.startsWith(line) && (shown.look==="in") === (!why && !!s.trim()),JSON.stringify(s));
    assert.equal(`c${i}: ${why ? "🫳 pushed off the table. "+why : "🐈 may come in"}`,answers[i],JSON.stringify(s));
  });
  assert(seen.in>100 && seen.out>100,JSON.stringify(seen));
  console.log(`PASS door: ${sources.length} cats, ${seen.in} came in`);
} finally { rmSync(work,{recursive:true}); }
