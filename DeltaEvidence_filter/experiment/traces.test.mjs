import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {decodeTrace} from './traces.mjs';

const bash = (id, command) => ({type:'tool_call',callId:id,tool:'bash',input:{command}});
const result = (id, value, status='completed') => ({type:'tool_result',callId:id,status,result:value});
function stream(...steps) {
  return Buffer.from(steps.flatMap((step,index) => [
    {type:'status',phase:'step_start',turn:1,step:index+1},
    ...step,
    {type:'status',phase:'step_end',turn:1,step:index+1}
  ]).map(e => JSON.stringify(e)).join('\n'));
}

test('uses the next native arguments after the entire current tool batch and strips envelopes', () => {
  const read = {type:'tool_call',callId:'b',tool:'read',input:{file_path:'data.txt'}};
  const run = decodeTrace(stream(
    [bash('a','cat mean.csv'),read,result('b','<path>data.txt</path>\n<type>file</type>\n<content>\n1: value 15\n(End of file - total 1 lines)\n</content>'),result('a','table only')],
    [{type:'text',text:'Narration must stay outside the target.'},bash('c','cat variance.csv'),result('c','private future output')]
  ));
  assert.equal(run.steps.length,2);
  assert.deepEqual(run.steps[0].receipts.map(e => e.stdout),['table only','value 15']);
  assert.equal(run.steps[0].inputText,'cat mean.csv\ndata.txt');
  assert.equal(run.steps[0].nextText,'cat variance.csv');
  assert.equal(run.steps[0].receipts[0].category,'read');
  assert.match(run.steps[0].receipts[0].sourceKey,/^[\da-f]{64}$/u);
  assert.equal(run.steps[1].nextText,'');
  assert.equal(run.steps[1].receipts[0].exitCode,null);
});

test('a denied action or missing receipt neither becomes evidence nor bridges to later actions', () => {
  const run = decodeTrace(stream(
    [bash('a','cat first'),result('a','visible')],
    [bash('b','cat second'),result('b','Error: {"allowed":false,"executed":false}','error')],
    [bash('c','cat third'),result('c','another result')],
    [bash('d','cat missing')],
    [bash('e','cat final'),result('e','final result')]
  ));
  assert.deepEqual(run.steps.map(step => step.nextText),['','','']);
  assert.equal(run.quality.incompleteBatches,1);
  assert.equal(run.steps.flatMap(step => step.receipts).length,3);
});

test('only execution data from a nested strategy receipt reaches the comparison', () => {
  const nested = {type:'tool_call',callId:'n',tool:'kz_strategy',input:{
    execute:true,tool:'bash',arguments:{command:'cat totals'},memory_review:'historical bookkeeping'}};
  const wrapper = {accepted:true,instruction:'internal instruction',execution:{
    receipt:{isError:false,value:{kind:'foreground',exitCode:1,stdout:{text:'',truncated:false},
      stderr:{text:'missing value',truncated:false}}}}};
  const run = decodeTrace(stream(
    [bash('a','cat totals'),result('a','some totals')],
    [nested,result('n',JSON.stringify(wrapper))]
  ));
  const [first,second] = run.steps;
  assert.equal(first.nextText,'cat totals');
  assert.equal(first.receipts[0].sourceKey,second.receipts[0].sourceKey);
  assert.equal(second.receipts[0].stderr,'missing value');
  assert.equal(second.receipts[0].exitCode,1);
  assert.equal(second.receipts[0].complete,true);
  assert.doesNotMatch(JSON.stringify(run),/historical bookkeeping|internal instruction/u);
});

const base = new URL('../../projects/hld-recuris-expansion-20261020/audit-three-20261021/path-tracing/',import.meta.url);
const copy = new URL('../../reports/hld-vs-recuris-losses-20261022/evidence/02-path-tracing/',import.meta.url);
for (const host of ['hld','recuris']) {
  const raw = new URL(host + '/agent/live/dsh.jsonl',base);
  const transcript = new URL(host + '/transcript.txt',copy);
  test(host + ' archive step boundaries match the independently numbered transcript',
    {skip:(!existsSync(raw) || !existsSync(transcript)) && 'workspace historical archive unavailable'},async () => {
      const original = decodeTrace(await readFile(raw));
      const exported = decodeTrace(await readFile(transcript),true);
      assert.ok(original.quality.labelledBatches > 100);
      // Avoid printing archival data if the comparison fails.
      assert.equal(JSON.stringify(original) === JSON.stringify(exported),true);
    });
}
