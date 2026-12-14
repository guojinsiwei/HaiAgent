import assert from 'node:assert/strict';
import {test} from 'node:test';
import {bodyModes,expandFold,projectBody} from './projections.mjs';

const view = (stdout, other={})=>({id:'E1', stdout,stderr:'',exitCode:0,complete:true,...other});
const fold = text=>projectBody('fold',view(text)).stdout;
test('exact body codecs preserve line numbers, repeated blocks, prefixes and terminal whitespace',()=>{
  const cases = [
    Array.from({length:20},(_,i)=>'[L'+(i+2+(i>7 ? 30:0))+'] '+(i===10 ? '[L55] literal' : 'a '+i)).join('\n'),
    Array.from({length:35},(_,i)=>'compile input fixtures for data collection '+i).join('\n')+'\n',
    'begin\n'+'identical observation about progress\n'.repeat(30)+'end\n',
  ];
  for (const text of cases) {
    assert.ok(fold(text).length<text.length);
    assert.equal(expandFold(fold(text)),text);
  }
});
test('codec escapes reserved data and handles empty suffixes, CRLF and Unicode',()=>{
  const headers = ['[literal stdout]\n','[exact: ↻N repeats previous line N more times]\n',
    '[exact: implicit [L#] advances one source line]\n','[exact: prepend to each line] '];
  const bodies = ['','x','\n','a\r\na\r\n','↻12\n','🌳\n','[L86] A\n[L87] '];
  for (const header of ['',...headers]) for (const body of bodies) {
    assert.equal(expandFold(fold(header+body)),header+body);
  }
  const p = 'row prefix for the shared fixture ';
  for (const t of [p+'123\n'+p+'234\n'+p+'345\n'+p, p+'1\n'+p+'2\n'+p+'3\n'+p+'\n']) {
    assert.equal(expandFold(fold(t)),t);
  }
  assert.throws(()=>expandFold(headers[1]+'x\n↻99999',100),/exceeds limit/);
});
test('long lines expose separated source spans, marked omission and exact local measurements',()=>{
  const a = 'a'.repeat(160), b = 'b'.repeat(320), d = 'd'.repeat(250);
  const text = a+' output fixtures/study/samples.csv '+b+' tolerance=0.0001913 '+d+' end\nsecond line';
  const result = projectBody('windows',view(text,{stderr:'note'}));
  assert.ok(result.stdout.length<text.length);
  assert.match(result.stdout,/fixtures\/study\/samples\.csv/u);
  assert.match(result.stdout,/tolerance=0\.0001913/u);
  assert.match(result.stdout,/full receipt by ID/u);
  assert.match(result.stdout,/…/u);
  assert.equal(result.stderr,'note');
  assert.deepEqual(projectBody('full',view(text)),{stdout:text,stderr:''});
});
test('outline retains score changes and definitions in context and names the omission',()=>{
  const lines = Array.from({length:18},(_,i)=>'ordinary progress text in the body of a long terminal receipt: '+i);
  lines[8]='class SensorTable:';
  lines[10]='  tolerance=0.0019';
  const text = lines.join('\n');
  const {stdout} = projectBody('outline',view(text));
  assert.ok(stdout.length<text.length);
  for (const line of [lines[0],lines[8],lines[10],lines.at(-1)]) assert.ok(stdout.includes(line));
  assert.match(stdout,/lines omitted/u);
});
test('all views preserve stderr, partial and error evidence; proposals cannot mutate inputs',()=>{
  const text = 'unchanged line\n'.repeat(80);
  const rows = [view(text,{exitCode:2}),view(text,{complete:false}),view(text,{stderr:'ValueError: invalid date\n'}),
    view('Traceback (most recent call last):\n'+text)];
  for (const r of rows) for (const mode of bodyModes) {
    const rendered = projectBody(mode,Object.freeze(r));
    assert.equal(rendered.stderr,r.stderr);
    assert.equal(rendered.stdout,r.stdout);
  }
  assert.throws(()=>projectBody('invented',view(text)),/Unknown/);
});
