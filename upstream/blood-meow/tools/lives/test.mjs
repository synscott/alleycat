// The page must replay the real captures, and the captures must still pass the ritual's checker.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { runInNewContext } from "node:vm";

const here = import.meta.dirname, root = resolve(here,"../.."), read = f => readFileSync(join(here,f),"utf8");
const script = read("index.html").match(/<script>([\s\S]*?)<\/script>/)[1];
const { RUNS, story } = runInNewContext(script+"\n({RUNS,story})");
const plain = x => JSON.parse(JSON.stringify(x));

for (const policy of ["restart","decline"]) {
  assert.equal(RUNS[policy],read(policy+".txt"),policy+" matches its capture");
  execFileSync("python3",["-B",join(root,"rv64/check_supervisor.py"),join(here,policy+".txt"),policy]);
}
const report = "line 103 (drop): pop from empty list";
const restart = plain(story(RUNS.restart)), decline = plain(story(RUNS.decline));
assert.deepEqual(restart.lives.map(l=>l.done ? "done" : [l.fault,l.generation,l.slot,l.choice,l.report].join()),
  [...Array(9)].map((_,i)=>[i+1,i+1,2,"restart",report].join()).concat("done"));
assert.deepEqual(decline.lives,[{report,generation:1,slot:2,choice:"decline",fault:1,tick:restart.lives[0].tick}]);
for (const run of [restart,decline]) { assert.equal(run.kept,"7"); assert.deepEqual(run.first,{report,generation:1,slot:2}); }
assert.deepEqual([restart.late,decline.late],[2,3]);
// A capture whose words and events disagree must not be shown.
assert.throws(()=>story(RUNS.restart.replace("@5:1:1477\n","")),/disagree/);
// "nine more tries" is line 25 of the recipe: num 9, or meow MeoW.
assert.equal(readFileSync(join(root,"tests/nine-lives.masm"),"utf8").split("\n")[24],"num 9");
assert.match(read("index.html"),/data-run="restart">meow MeoW<[\s\S]*data-run="decline">meow meow</);
console.log("PASS crash a cat: both captures replay as recorded");
