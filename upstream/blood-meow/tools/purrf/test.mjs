// Run with node tools/purrf/test.mjs. Exercise the parser shipped in the offline page.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';

const html = readFileSync(new URL('./viewer.html', import.meta.url), 'utf8');
const model = html.split('const fixture=')[1].split('let trace,active')[0];
const {parse, fixture, clockFixture} = runInNewContext('const fixture=' + model + '\n;({parse,fixture,clockFixture})', {Blob});
const boot = parse(fixture);
assert.equal(boot.events.length, 26);
assert.equal(boot.counts.resume, 8);
assert.equal(boot.queued, 0);

const clock = parse(clockFixture);
assert.equal(clock.events.length, 36);
assert.equal(clock.span, 300293900n);
assert.equal(clock.totals.wait, 1454700n);
assert.equal(clock.totals.sleeping, 599700600n);
assert.equal(clock.totals.idling, 299410000n);
assert.equal(clock.counts.interrupt, 3);
assert.equal(clock.counts.idle, 3);
assert.equal(clock.events.filter(e=>e.action==='resume' && e.pid==='4').length, 2);
assert.equal(clock.events.filter(e=>e.action==='wake').map(e=>e.pid).join(','), '2,3,1');

const header = '@clock:mtime:10000000\n';
const frames = '@0:1:1\n@1:1:3\n@3:1:4\n@6:1:5\n@9:0:6\n@8:0:25\n@7:1:26\n@0:1:30\n@1:1:35\n@5:1:40\n';
const trace = parse('boot transcript\n' + header + frames);
assert.equal(trace.totals.wait, 700n); // (3−1) + (35−30) ticks, not wake → resume
assert.equal(trace.totals.running, 600n);
assert.equal(trace.totals.sleeping, 2100n);
assert.equal(trace.counts.resume, 2);
assert.equal(trace.events.at(-1).t, 4000n);
assert.equal(trace.queued, 0);
assert.equal(parse(header + frames).span, 3900n);
assert.equal(parse(header + '@0:1:18446744073709551615\n').first, 1844674407370955161500n);
assert.equal(parse(header + frames.replace('@9:0:6\n@8:0:25\n', '')).totals.idling, 0n);
assert.equal(parse(header + '@8:0:1\n@9:0:2\n').totals.idling, 0n);
assert.equal(parse('@clock:mtime:1000000\n' + frames).totals.wait, 7000n);
assert.throws(() => parse('@clock:mtime:3\n' + frames), /Unsupported clock/);
for (const malformed of [
    header, frames, header + frames.trimEnd(), header + frames + '\n', header + header + frames,
    '@clock:mtime:0\n' + frames, '@clock:cycle:10000000\n' + frames, header + '@0:01:3\n',
    header + '@0:1:1_0\n', header + '@0:1:18446744073709551616\n',
    header + '@0:18446744073709551616:1\n', header + '@0:1:3\n@1:1:2\n',
    header + '@0:0:3\n', header + '@9:1:3\n', header + '@8:1:3\n',
    header + '@7:1:3\n', header + '@6:1:3\n', header + frames.replace('@0:1:30\n', ''),
    header + frames.replace('@7:1:26\n', ''), header + frames.replace('@3:1:4\n', ''),
]) assert.throws(() => parse(malformed), /./, malformed);

// Reject overlap at either boundary, even when the trace ends before either interval closes.
const running = '@0:1:1\n@1:1:2\n';
const idle = '@9:0:3\n';
for(const end of ['', '@8:0:5\n@5:1:6\n']){
    assert.throws(() => parse(header + running + idle + end), /idle while a task is running/);
    assert.throws(() => parse(header + '@0:1:1\n' + idle + '@1:1:4\n' + end), /hart is idle/);
}
assert.throws(() => parse(header + idle + '@0:1:3\n'), /hart is idle/);
assert.equal(parse(header + idle).lanes.get('0').parts.at(-1).open, true);
assert.equal(parse(header + running).lanes.get('1').parts.at(-1).open, true);

// Equal deadlines: one alarm, two wakes. Each runnable wait starts at its own enqueue.
const twins = parse(header + '@0:2:0\n@1:2:0\n@3:2:9\n@6:2:10\n@0:3:11\n@1:3:11\n@3:3:19\n@6:3:20\n'
    + '@9:0:30\n@8:0:1000\n@7:2:1001\n@0:2:1002\n@7:3:1003\n@0:3:1004\n'
    + '@1:2:1110\n@5:2:1500\n@1:3:1696\n@5:3:1700\n');
assert.equal(twins.events.at(-4).dt, 10800n);
assert.equal(twins.events.at(-2).dt, 69200n);
assert.equal(twins.totals.wait, 80000n);
assert.equal(twins.totals.sleeping, 197400n);
assert.equal(twins.totals.idling, 97000n);

const tasks = n => Array.from({length:n}, (_,i) => '@0:'+(i+1)+':1\n').join('');
assert.equal(parse(header + tasks(512)).lanes.size, 512);
assert.equal(parse(header + tasks(511) + idle).lanes.size, 512);
assert.throws(() => parse(header + tasks(512) + idle), /Limit of 512 lanes/);
assert.throws(() => parse(header + tasks(513)), /Limit of 512 lanes/);

// A dropped count describes the unseen tail. It is not an event or a timestamp.
const prefix = header + '@0:1:1\n@1:1:1\n@3:1:1\n'.repeat(85) + '@0:1:4\n';
const footer = '@dropped:1\n';
const complete = parse(prefix);
assert.equal(complete.dropped, 0n);
assert.equal(parse(prefix + '@1:1:5\n').events.length, 257); // unmarked streams need not be capped
assert.equal(boot.dropped, 0n);
const truncated = parse(prefix + footer);
assert.equal(truncated.dropped, 1n);
// Only the serial frames after @clock are protocol. Earlier lines are program output.
for(const transcript of ['@dropped: coffee\n', '@dropped:99\n']){
    assert.deepEqual(parse(transcript + clockFixture), clock);
    assert.deepEqual(parse(transcript + prefix + footer), truncated);
    assert.throws(() => parse(transcript + fixture)); // JSONL has no transcript
}
assert.equal(truncated.events.length, 256);
assert.deepEqual(truncated.events, complete.events);
assert.deepEqual(truncated.totals, complete.totals);
assert.equal(truncated.last, 400n);
assert.equal(truncated.queued, 1);
assert.equal(truncated.lanes.get('1').parts.at(-1).open, true);
assert.equal(parse('boot\n'+prefix+'@dropped:18446744073709551615\n').dropped, 18446744073709551615n);
// PID 4 finished in the transcript, but its final captured event was resume.
const cutoff = parse('finished 4\n' + header + '@0:1:1\n@1:1:1\n@3:1:1\n'.repeat(84)
    + '@0:1:2\n@2:1:3\n@0:4:5\n@1:4:7\n@dropped:151\n');
assert.equal(cutoff.dropped, 151n);
assert.equal(cutoff.lanes.get('4').state, 'resume');
assert.equal(cutoff.lanes.get('4').parts.at(-1).open, true);
assert.equal(cutoff.totals.running, 0n);
assert.equal(cutoff.totals.wait, 200n);
assert.equal(cutoff.counts.done, 0);
for(const n of ['', '0', '01', '-1', '+1', '1.0', '1 ', ' 1', '1\r', '18446744073709551616', '1'.repeat(21)])
    assert.throws(() => parse(prefix+'@dropped:'+n+'\n'), /dropped count/);
for(const malformed of [
    header+footer, prefix.slice(0,-7)+footer, prefix+'@1:1:5\n'+footer,
    prefix+footer+footer, prefix+footer+'@1:1:5\n', prefix+footer+'\n', prefix+footer.trimEnd(),
    fixture+footer,
]) assert.throws(() => parse(malformed));

// Execute the shipped presentation and probe, not a copy of their wording.
// Layout/selection are covered in the browser; this tiny DOM retains text and visibility.
class Element {
    children = [];
    textContent = '';
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    add(child) { this.append(child); }
}
const elements = new Map();
const document = {
    getElementById(id) {
        if (!elements.has(id)) elements.set(id, new Element());
        return elements.get(id);
    },
    createElement() { return new Element(); },
};
const presentation = html.split('<script>')[1].split('function pos(t)')[0];
const ui = runInNewContext(presentation + `
function paste() {}
function draw() {}
function select() {}
;({show, probe:run.onclick})`, {
    Blob, document, Option: Element, WebAssembly, atob,
});
const textOf = element => element.textContent + element.children.map(textOf).join('');
const element = id => document.getElementById(id);
ui.show(prefix + footer, 'captured prefix');
assert.equal(element('loss').hidden, false);
assert.match(element('loss').textContent, /1 event dropped/);
assert.match(element('loss').textContent, /first 256 events/);
assert.match(element('loss').textContent, /last known, not final/);
assert.equal(element('timelineTitle').textContent, 'Timeline · last known states');
assert.match(textOf(element('summary')), /Queue at cutoff/);
await ui.probe();
assert.match(element('probeResult').textContent, /^Captured prefix only · .*matches JavaScript/);
ui.show(prefix + '@dropped:18446744073709551615\n', 'saturated prefix');
assert.match(element('loss').textContent, /at least 18446744073709551615 events dropped/);
ui.show(fixture, 'unmarked trace');
assert.equal(element('loss').hidden, true);
assert.equal(element('loss').textContent, '');
assert.equal(element('timelineTitle').textContent, 'Timeline');
assert.match(textOf(element('summary')), /Queue balance ✓/);
await ui.probe();
assert.match(element('probeResult').textContent, /matches JavaScript/);
assert.doesNotMatch(element('probeResult').textContent, /Captured prefix only/);

// A requeue is a new provenance decision, even after cancellation of the same PID.
const mixed = [
    ['enqueue','recipe'], ['cancel'], ['enqueue'], ['resume'], ['yield'],
    ['enqueue','recipe'], ['resume'], ['yield'], ['enqueue'],
].map(([event,enqueue_source],t_ns)=>JSON.stringify({event,pid:4,t_ns,enqueue_source})).join('\n');
const turns = parse(mixed);
assert.equal(turns.events.map(e=>e.enqueueSource).join(','),'recipe,recipe,unknown,unknown,,recipe,recipe,,unknown');
assert.equal(turns.queued,1);
assert.equal(turns.totals.wait,2n);
assert.equal(turns.totals.lost,1n);
assert.equal(boot.events.find(e=>e.action==='resume').enqueueSource,'unknown');
for(const enqueue_source of ['unknown','Recipe',1,null,true,['recipe'],{}])
    assert.throws(()=>parse(JSON.stringify({pid:4,t_ns:0,event:'enqueue',enqueue_source})), /enqueue_source/);
assert.throws(()=>parse('{"pid":4,"ns":0,"event":"enqueue"}\n{"pid":4,"ns":1,"event":"resume","enqueue_source":"recipe"}'), /enqueue_source/);

const marker='@enqueue:recipe\n';
const marked=parse(header+marker+frames);
assert.deepEqual(marked.totals,trace.totals);
assert.equal(marked.events.length,trace.events.length);
for(const e of marked.events)assert.equal(e.enqueueSource,['enqueue','resume'].includes(e.action)?'recipe':undefined);
assert.deepEqual(parse(marker+'@enqueue:coffee\n'+header+frames),trace);
const markedPrefix=prefix.replace(header,header+marker);
const markedLoss=parse(marker+markedPrefix+footer);
assert.equal(markedLoss.events.length,256);
assert.equal(markedLoss.dropped,1n);
assert.equal(markedLoss.events.at(-1).enqueueSource,'recipe');
assert.deepEqual(markedLoss.totals,truncated.totals);
for(const raw of [
    header+marker+marker+frames,header+frames+marker,header+'@enqueue:other\n'+frames,
    header+marker.trimEnd(),header+marker,header+'@enqueue:recipe \n'+frames,
    markedPrefix.slice(0,-7)+footer,markedPrefix+'@1:1:5\n'+footer,markedPrefix+footer+marker,
    marker+frames,
])assert.throws(()=>parse(raw));
ui.show(mixed,'mixed sources');
assert.match(textOf(element('summary')), /Enqueues: 2 recipe · 2 unknown/);
ui.show(markedPrefix+footer,'marked capture');
assert.match(textOf(element('summary')), /Enqueues: 86 recipe · 0 unknown/);
ui.show(fixture,'legacy');
assert.match(textOf(element('summary')), /Enqueues: 0 recipe · 9 unknown/);
