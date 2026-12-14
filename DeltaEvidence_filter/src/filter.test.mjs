import test from 'node:test';
import assert from 'node:assert/strict';
import {createDelivery} from './baseline.mjs';
import {checked,createFilter,makePolicy} from './filter.mjs';
import {assessPolicy,learnPolicy,profileRun} from './learning.mjs';

const host = 'host-A';
const invocation = 'a'.repeat(64);
const policy = (rules,inputs = ['train-a'],options) => makePolicy(host,rules,inputs,options);
function receipt(n, stdout, props={}) {
  return {id:'E'+n,tool:'inspect',category:'read',stdout,stderr:'',complete:true,exitCode:0,...props};
}
function sample(taskId,where='tail',agent=host) {
  const lines = Array.from({length:24},(_,i) => 'row '+i+' retained for inspection');
  lines[where === 'tail' ? 23 : 10] = 'artifact: solve_matrix.csv';
  const steps = [{inputText:'list outputs',nextText:'read solve_matrix.csv',
    receipts:[receipt(1,lines.join('\n'))]}];
  return {host:agent,taskId,steps};
}
function traceViews(policyFile,extra={}) {
  const shown = [];
  const filter = createFilter({host,taskId:'unseen',policy:policyFile,trial:true,
    onView({rendered,mode}) {shown.push({rendered,mode});},...extra});
  return {filter,shown};
}

test('ordinary host defaults to frozen front-end and supports isolated sessions',() => {
  const rows = sample('new').steps[0].receipts;
  const f = createFilter({host});
  assert.equal(f.observe(rows),createDelivery().observe(rows));
  assert.equal(JSON.parse(f.recall('E1').text).stdout,rows[0].stdout);
  assert.throws(() => createFilter({host:'other'}).recall('E1'),/Unknown/);
});

test('snapshots are pinned and rejected outside their host, stage and task split',() => {
  const candidate = policy({inspect:'focus'});
  const active = policy({inspect:'focus'},['train-a'],{stage:'active',validatedOn:['validation-a']});
  assert.throws(() => createFilter({host,policy:candidate,taskId:'new'}),/admitted/);
  for (const options of [{},{trial:true},{allowTransfer:true}]) {
    assert.throws(() => createFilter({host:'host-B',policy:active,taskId:'new',...options}),/admitted/);
  }
  const transferred = createFilter({host:'host-B',policy:candidate,taskId:'new',trial:true,allowTransfer:true});
  assert.match(transferred.observe(sample('new').steps[0].receipts),/excerpt/);
  for (const taskId of ['train-a','validation-a',undefined,{},42,'  ']) {
    assert.throws(() => createFilter({host,policy:active,taskId}),/task identity/);
  }
  assert.throws(() => checked({...candidate,rules:{inspect:'reference'}}),/digest/);
  const pinned = createFilter({host,policy:active,taskId:'new'});
  active.rules.inspect = 'full'; // Mutating the caller-owned copy cannot affect a running task.
  assert.match(pinned.observe(sample('new').steps[0].receipts),/excerpt/);
});

test('changes compare only matching invocation keys and keep exact raw receipts retrievable',() => {
  const {filter,shown} = traceViews(policy({check:'changes'}));
  const make = (n,metric,key) => receipt(n,'unchanged banner '.repeat(30)+'\nsimilarity: '+metric,{
    sourceKey:key, category:'test', stderr:'diagnostic channel intact'});
  const one = make(1,'0.977',invocation),two = make(2,'0.988',invocation);
  filter.observe([one,two]);
  assert.equal(shown[0].rendered.stdout,one.stdout);
  assert.match(shown[1].rendered.stdout,/compared with E1/);
  assert.match(shown[1].rendered.stdout,/similarity: 0\.977 -> 0\.988/);
  assert.equal(shown[1].rendered.stderr,two.stderr);
  assert.equal(JSON.parse(filter.recall('E2').text).stdout,two.stdout);
  const foreign = make(3,'0.989','b'.repeat(64));
  filter.observe([foreign]);
  assert.equal(shown.at(-1).rendered.stdout,foreign.stdout);
  filter.resetContext();
  const next = make(4,'0.991',invocation);
  filter.observe([next]);
  assert.equal(shown.at(-1).rendered.stdout,next.stdout);
});

test('discarded deliveries cannot supply phantom evidence references, duplicate outputs recover by ID',() => {
  const {filter,shown} = traceViews(policy({inspect:'reference'}));
  const text = 'observed content '.repeat(18);
  const aborted = filter.prepare([receipt(1,text)]);
  aborted.discard();
  assert.throws(() => filter.recall('E1'),/Unknown/);
  filter.observe([receipt(1,text)]);
  assert.equal(shown.at(-1).rendered.stdout,text);
  filter.observe([receipt(2,text)]);
  assert.match(shown.at(-1).rendered.stdout,/same output as E1/);
  assert.equal(JSON.parse(filter.recall('E2').text).stdout,text);
  filter.observe([receipt(3,text,{complete:false})]);
  assert.equal(shown.at(-1).rendered.stdout,text);
});

test('training requires two informative distinct tasks, protects observed anchor and separates hosts',() => {
  const train = ['training-1','training-2'].map(id => sample(id));
  const learned = learnPolicy(host,train);
  assert.equal(learned.stage,'candidate');
  assert.equal(learned.rules.inspect,'focus');
  assert.deepEqual(learned.trainedOn,['training-1','training-2']);
  assert.equal(learnPolicy(host,train.slice(1)).rules.inspect,'full');
  assert.equal(learnPolicy(host,[train[0],sample('training-2','middle')]).rules.inspect,'full');
  assert.throws(() => learnPolicy(host,[train[0],train[0]]),/overlap|uplicate/);
  assert.throws(() => learnPolicy(host,[sample('training-2','tail','host-B')]),/host/);
  const [row] = profileRun(sample('lost','middle')).rows;
  assert.equal(row.newUse,1);
  assert.equal(row.variants.full.newHits,1);
  assert.equal(row.variants.focus.lostNew,1);
});

test('promotion requires cheaper paired deliveries, two supported held-out tasks and zero losses',() => {
  const candidate = learnPolicy(host,[sample('t1'),sample('t2')]);
  const held = [sample('v1'),sample('v2')];
  const passed = assessPolicy(candidate,held);
  assert.equal(passed.accepted,true);
  assert.ok(passed.candidateBytes < passed.baselineBytes);
  assert.deepEqual(passed.active.validatedOn,['v1','v2']);
  assert.equal(passed.active.stage,'active');
  assert.equal(checked(passed.active).id,passed.active.id);
  for (const rows of [[],held.slice(0,1),[held[0],sample('v2','middle')]]) {
    const assessed = assessPolicy(candidate,rows);
    assert.equal(assessed.accepted,false);
    assert.equal(assessed.active,null);
  }
  assert.equal(assessPolicy(policy({inspect:'full'}),held).accepted,false);
  for (const rows of [[sample('t1')],[held[0],held[0]],[sample('v1','tail','host-B')]]) {
    assert.throws(() => assessPolicy(candidate,rows),/host|overlap/);
  }
  assert.throws(() => assessPolicy(candidate,held,passed.active),/arent mismatch/);
});

test('later generations link to the active parent and keep all prior tasks out of new training',() => {
  const parent = assessPolicy(learnPolicy(host,[sample('t1'),sample('t2')]),[sample('v1'),sample('v2')]).active;
  for (const prior of ['t2','v1']) {
    assert.throws(() => learnPolicy(host,[sample(prior)],parent),/overlap/);
  }
  const next = learnPolicy(host,[sample('t3'),sample('t4')],parent);
  assert.equal(next.parent,parent.id);
  assert.deepEqual(next.trainedOn,['t1','t2','t3','t4']);
  assert.deepEqual(next.validatedOn,['v1','v2']);
  assert.throws(() => assessPolicy(next,[sample('future1')]),/arent mismatch/);
  assert.throws(() => createFilter({host,policy:next,trial:true,taskId:'v1'}),/task identity/);
  assert.equal(assessPolicy(next,[sample('future1'),sample('future2')],parent).accepted,false);
  // Reusing the existing active snapshot after rejection recovers its exact rendering.
  const rows = sample('future3').steps[0].receipts;
  const local = createFilter({host,policy:parent,taskId:'future3'});
  const restored = createFilter({host,policy:JSON.parse(JSON.stringify(parent)),taskId:'future3'});
  assert.equal(local.observe(rows),restored.observe(rows));
});

test('the gate detects broken lineage even with a structurally valid candidate digest',() => {
  const parent = assessPolicy(learnPolicy(host,[sample('t1'),sample('t2')]),[sample('v1'),sample('v2')]).active;
  for (const [train,validation] of [[['t2','t3'],['v1','v2']], [['t1','t2','t3'],['v1']]]) {
    const damaged = policy(parent.rules,train,{parent:parent.id,validatedOn:validation});
    assert.equal(checked(damaged).id,damaged.id);
    assert.throws(() => assessPolicy(damaged,[sample('new-a'),sample('new-b')],parent),/lineage/);
  }
  assert.throws(() => policy({},['old'],{validatedOn:['old']}),/lineage/);
});
