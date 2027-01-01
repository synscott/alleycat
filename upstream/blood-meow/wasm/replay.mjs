// One instance per trace. JS owns the context, so the first argument is 0.
// Wasm i64 crosses the JS boundary as BigInt; take writes a u64 into guest memory.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const [file, mode, fixture] = process.argv.slice(2);
assert.ok(mode === 'wait' || mode === 'resume');
const observer = mode === 'wait';
const counts = Array(6).fill(0), buckets = Array(5).fill(0);
const marks = new Map(), emitted = [];
let lost = 0;
const env = {
  purrf_emit(_, kind, pid, ns) {
    if (emitted.length === 4096) lost++;
    else emitted.push([kind, pid, BigInt.asUintN(64, ns)]);
  },
  purrf_count(_, kind) { counts[Number(kind)]++; },
  purrf_bucket(_, ns) {
    const t = BigInt.asUintN(64, ns);
    buckets[t < 1000n ? 0 : t < 10000n ? 1 : t < 100000n ? 2 : t < 1000000n ? 3 : 4]++;
  },
  purrf_mark(_, pid, ns) {
    if (marks.has(pid) || marks.size >= 4096) return -1;
    marks.set(pid, ns);
    return 0;
  },
  purrf_take(_, pid, out) {
    if (!marks.has(pid)) return -1;
    new DataView(memory.buffer).setBigUint64(out, marks.get(pid), true);
    marks.delete(pid);
    return 0;
  },
};

const bytes = readFileSync(file);
assert.ok(WebAssembly.validate(bytes));
const mod = new WebAssembly.Module(bytes);
const imports = WebAssembly.Module.imports(mod).map(i => i.module + '.' + i.name);
assert.deepEqual(imports.sort(), observer ? Object.keys(env).map(k => 'env.' + k).sort() : []);
const {memory, purrf_probe: probe} = new WebAssembly.Instance(mod, {env}).exports;
const kinds = ['enqueue', 'resume', 'cancel', 'yield', 'fault', 'done'];
const events = readFileSync(fixture, 'utf8').trim().split('\n').map((row, i) => {
  const [name, pid] = row.split('\t');
  return [BigInt(kinds.indexOf(name)), BigInt(pid), BigInt(i + 1) * 2000n];
});
assert.equal(events.length, 26);
let matches = 0;
for (const event of events) {
  const result = probe(0, ...event);
  assert.equal(result, Number(observer || event[0] === 1n));
  matches += result;
}
assert.equal(matches, observer ? 26 : 8);
assert.deepEqual(emitted, observer ? events : []);
assert.deepEqual(counts, observer ? [9,8,1,5,1,2] : [0,0,0,0,0,0]);
assert.deepEqual(buckets, observer ? [0,3,5,0,0] : [0,0,0,0,0]);
assert.equal(marks.size, 0);
assert.equal(lost, 0);
console.log(mode, bytes.length, 'bytes;', imports.length, 'imports;', matches, 'matches');
