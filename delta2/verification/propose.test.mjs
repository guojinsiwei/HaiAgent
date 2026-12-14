import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {assertCandidate, loadTraining, propose} from '../evolution/propose.mjs';
import {makeWorkflow, readWorkflow, seedWorkflow} from '../src/workflow.mjs';

const trigger = 'repeated_observation_loop';
const seed = seedWorkflow();
const sha = s => createHash('sha256').update(s).digest('hex');
function action(n, route, checkStatus) {
  const callId = 'c' + n, id = 'E' + n;
  return [{event:'semantic_route_action',callId,route_id:route},
    {event:'outcome',callId,evidence:{id,callId,complete:true,executed:true,checkStatus}},
    {event:'semantic_route_observation',route_id:route,evidence_id:id,complete:true,check_status:checkStatus}];
}
function run(taskId,axis,parent=seed,fallback=false) {
  const workflowId = parent.id, nodes = parent.workflow.branches[trigger] ?? ['plan'];
  const sw = (revision,from,to,evidence_ids) => ({
    event:'semantic_route_switched',source:'planner',revision,from,to,
    trigger:{kind:trigger,evidence_ids},contrast:{dimension:axis}
  });
  const events = [{event:'delta2_workflow_loaded',workflowId,taskId},
    ...action(1,'D1'),...action(2,'D1'),
    {event:fallback?'delta2_workflow_fallback':'delta2_workflow_executed',
      workflowId,trigger,routeId:'D2',revision:2,node:'compare',nodes},
    sw(2,'D1','D2',['E1','E2']),...action(3,'D2',fallback?'public_check_passed':'unknown'),...action(4,'D2'),
    sw(3,'D2','D3',['E3','E4'])];
  return {taskId,trialId:'trial-'+taskId,journalSha256:sha(taskId),reward:1,events};
}
const train = (...runs) => ({split:'train',runs});
const candidate = () => propose(seed,train(run('task1','mechanism'),run('task2','target')));
const active = c => ({...c,stage:'active',validationTaskIds:['valid1','valid2'],
  excludedTaskIds:[...c.excludedTaskIds,'valid1','valid2'].sort()});

test('solver reads only canonical, immutable workflow and ignores history metadata', () => {
  const one = makeWorkflow({version:1,branches:{monitor_stalled:['plan'],[trigger]:['propose','plan']}});
  assert.deepEqual(Object.keys(one.workflow.branches),[trigger]);
  const dir = mkdtempSync(path.join(tmpdir(),'delta2-graph-'));
  try {
    const file = path.join(dir,'workflow.json');
    writeFileSync(file, JSON.stringify({...one,training:['private example']}));
    assert.deepEqual(readWorkflow(file),one);
    assert.throws(()=>readWorkflow(file).workflow.branches[trigger].push('plan'));
    writeFileSync(file,JSON.stringify({...one,id:'outdated'}));
    assert.throws(()=>readWorkflow(file),/checksum/);
  } finally { rmSync(dir,{recursive:true}); }
  for (const branches of [{['arbitrary task']:['plan']},{[trigger]:['compare','plan']},{[trigger]:['bash','plan']}])
    assert.throws(()=>makeWorkflow({version:1,branches}));
  assert.throws(()=>makeWorkflow({version:1,branches:{},extra:'text'}));
  assert.deepEqual(readWorkflow(),seed);
});

test('a single switch mutation is deterministic; conflict and duplicated or incomplete observations cannot vote', () => {
  const a = run('task1','mechanism'), b = run('task2','target');
  const c = candidate();
  assert.equal(c.id,propose(seed,train(b,a)).id);
  assert.deepEqual(c.mutation,{trigger,from:['plan'],to:['propose','compare','plan']});
  const same = propose(seed,train(a,run('task2','mechanism')));
  assert.deepEqual(same.mutation.to,['propose','plan']);
  assert.throws(()=>propose(seed,train(a,a)),/Repeated/);
  const broken = run('task2','target');
  for (const e of broken.events) if (e.event === 'outcome') e.evidence.executed=false;
  assert.throws(()=>propose(seed,train(a,broken)),/No supported/);
  const bad = {...c,mutation:{...c.mutation,from:c.mutation.to}};
  assert.throws(()=>assertCandidate(seed,bad),/Mutation/);
  assert.throws(()=>assertCandidate(seed,{...c,trainingTaskIds:['task1','unrelated']}),/exclusions/);
});

test('a measured ordinary-plan recovery can remove one stage in a later generation', () => {
  const c = candidate(), p = active(c);
  const examples = train(run('new1','target',p,true),run('new2','target',p,true));
  const child = propose(p,examples);
  assert.equal(child.parentId,c.id);
  assert.deepEqual(child.mutation.to,['propose','plan']);
  assert.equal(child.generation,2);
  assert.deepEqual(child.excludedTaskIds,['new1','new2','task1','task2','valid1','valid2']);
  assert.throws(()=>propose(c,examples),/promoted/);
  assert.throws(()=>propose(p,train(run('valid2','target',p,true))),/previously/);
  assert.throws(()=>propose(p,train(run('wrong','target',seed,true))),/pinned/);
  assert.throws(()=>propose(p,{...examples,bootstrap:'historical-hld'}),/restricted/);
  const invalid = {...examples.runs[1],events:examples.runs[1].events.filter(e=>e.event!=='delta2_workflow_fallback')};
  assert.throws(()=>propose(p,train(examples.runs[0],invalid)),/No supported/);
});

test('real legacy journals bootstrap an executable child on the seed only', () => {
  const historical = fileURLToPath(new URL('./historical-train.json',import.meta.url));
  const training = loadTraining(historical);
  assert.throws(()=>propose(seed,{...training,bootstrap:undefined}),/pinned/);
  const c = propose(seed,training);
  assert.deepEqual(c.workflow.branches,{[trigger]:['propose','compare','plan']});
  assert.equal(c.trainingTaskIds.length,3);
  assert.equal(c.stage,'candidate');
});
