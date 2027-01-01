import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import test from "node:test";

const read = path => readFileSync(new URL(path, import.meta.url), "utf8");
const script = read("index.html").match(/<script>([\s\S]*?)<\/script>/)[1];
const { parse, describe, DEMO } = runInNewContext(script+"\n({parse,describe,DEMO})", { Blob });
const root = "!\n@fond:runtime\n@task*:0:0:0:0:0:0\n@stack:0\n";

test("demo matches the pre-#22 QEMU capture byte for byte", () => {
  assert.equal(DEMO, read("child.fond"));
  const {tasks, warning, trap, line} = parse(DEMO);
  assert.equal(warning,null);
  assert.equal(trap,null);
  assert.equal(line,null);
  assert.equal(tasks[0].words[0],7n);
  assert.equal(tasks[1].words.length,0);
  assert.equal(tasks[1].current,true);
  assert.equal(tasks[1].pid,tasks[0].pid);
  assert.equal(parse(root).tasks[0].active,0n);
});

test("trap registers and optional line are distinct, including after UART chatter", () => {
  const data = parse("kitchen"+root.replace("runtime","trap:2:2147491912:3221229683\n@line:42").replaceAll("\n","\r\n"));
  assert.equal(data.warning,null);
  assert.equal(data.trap.join(","),"2,2147491912,3221229683");
  assert.equal(data.line,42n);
  assert.equal(parse(DEMO.replace("runtime","runtime\n@line:1")).line,1n);
});

test("keep all bits; recognize tags by top byte, not sign", () => {
  const max = (1n<<64n)-1n;
  const words = [max, ...[129n,130n,131n,132n].map(tag => (tag<<56n)+3n)];
  const data = parse(root.replace("*:0:0:0:0","*:0:0:5:8").trimEnd()+":"+words.join(":")+"\n");
  assert.equal(data.warning,null);
  assert.equal(data.tasks[0].words.join(","),words.join(","));
  ["signed view: -1","string address","vector index","map index","fiber slot"].forEach((name,i) =>
    assert.ok(describe(data.tasks[0].words[i]).includes(name)));
});

test("unknown, ambiguous or oversized capture cannot become the demo", () => {
  for (const text of ["",root.slice(2),root+root,root.replace("runtime","trap:1:2"),
    root.replace("runtime","trap:2:3:18446744073709551616"),"é".repeat(524288)+root])
    assert.throws(()=>parse(text));
});

test("reject bad frames and bounds; only show prior pairs on truncation", () => {
  for (const text of [root.slice(0,-1), root+"junk\n", root.replace("*",""),
    DEMO.replace("@task:","@task*:"),DEMO.replace("@task*:1","@task*:2"),
    DEMO.replace("@stack:1","@stack:0"), DEMO.replace("@stack:1","@stack:1:0"),
    ...["-1","0x11","00","1e1","18446744073709551616","<img>"].map(s=>DEMO.replace(":7",":"+s)),
    ...["0","1\n@line:2"].map(s=>root.replace("runtime","runtime\n@line:"+s)),
    ...["33:0:0:0","0:9:0:0","0:0:2:0","0:0:1:2"].map(s=>root.replace("0:0:0:0\n",s+"\n"))])
    assert.match(parse(text).warning,/Incomplete/);
  assert.equal(parse(DEMO.slice(0,-1)).tasks.length,1);
});

test("eight slots, 32 words each; no ninth slot", () => {
  const pair = i => "@task:"+i+":1:32:0:1:0\n@stack:"+i+":18446744073709551615".repeat(32)+"\n";
  const full = "!\n@fond:runtime\n"+Array.from({length:8},(_,i)=>pair(i)).join("").replace("@task:7","@task*:7");
  assert.equal(parse(full).warning,null);
  assert.equal(parse(full+pair(8)).tasks.length,8);
  assert.match(parse(full+pair(8)).warning,/Incomplete/);
});
