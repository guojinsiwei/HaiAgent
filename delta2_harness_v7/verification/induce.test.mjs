import assert from 'node:assert/strict';
import test from 'node:test';
import {propose} from '../evolution/induce.mjs';
import {decide,featuresFor,seedPolicy} from '../src/evolved-policy.mjs';

const sample=(task,features,preferred='review',weight=1)=>({task,features,preferred,weight});
const vote=(features,preferred)=>['one','two'].map(t=>sample(t,features,preferred));
const action=(p,x)=>decide(p,{...featuresFor(),...x}).action;
const seed=seedPolicy();

test('thresholds come from observations, not an inventory of candidate policies',()=>{
  for (const repeats of [2,4,7,10]) {
    const data=[sample('private/one',{history:1,repeats}),sample('private/two',{history:1,repeats:repeats+1})];
    const {policy,edits}=propose(seed,data);
    assert.equal(edits[0].support,2);
    assert.equal(edits[0].kind,'insert');
    assert.equal(action(policy,{history:1,repeats}),'review');
    assert.equal(action(policy,{history:1,repeats:repeats-1}),'continue');
    assert.equal(action(policy,{history:0,repeats}),'continue');
    assert.deepEqual(propose(seed,data.reverse()),{policy,edits});
    assert.doesNotMatch(JSON.stringify({policy,edits}),/private/);
  }
});

test('synthesize a conjunction, then narrow it on new counterexamples and inherit it',()=>{
  const goal={inspections:4,failures:2};
  const generation1=propose(seed,[
    ...vote(goal,'compare'),sample('progress',{inspections:4,failures:1},'continue'),
    sample('checking',{inspections:3,failures:2},'continue')
  ]);
  const parent=JSON.parse(JSON.stringify(generation1.policy));
  assert.equal(parent.rules[0].when.length,3);
  assert.equal(action(parent,goal),'compare');
  assert.equal(action(parent,{inspections:5}),'continue');
  assert.equal(action(parent,{failures:3}),'continue');
  assert.equal(action(parent,{history:1,...goal}),'continue');
  const harder={...goal,inspections:6};
  const feedback=[...vote(goal,'continue'),sample('deeper',harder,'compare')];
  const next=propose(parent,feedback);
  assert.equal(next.edits[0].kind,'replace');
  assert.equal(action(next.policy,goal),'continue');
  assert.equal(action(next.policy,harder),'compare');
  assert.deepEqual(parent,generation1.policy);
  const third=propose(next.policy,vote({history:1,repeats:8}));
  assert.equal(third.policy.rules.length,2);
  assert.equal(action(third.policy,harder),'compare');
  assert.deepEqual(propose(third.policy,feedback),{policy:third.policy,edits:[]});
});

test('correct stale actions and retire a rule on repeated regressions',()=>{
  const x={edits:3,checks:2};
  const first=propose(seed,vote(x));
  const second=propose(first.policy,vote(x,'compare'));
  assert.equal(second.edits[0].kind,'replace');
  assert.equal(second.policy.rules.length,1);
  assert.equal(action(second.policy,x),'compare');
  const third=propose(second.policy,vote(x,'continue'));
  assert.equal(third.edits[0].kind,'delete');
  assert.deepEqual(third.policy,seed);
  assert.deepEqual(propose(third.policy,vote(x,'continue')).edits,[]);
});

test('earlier interventions can extend an inherited rule without shadow copies',()=>{
  const old=propose(seed,vote({history:1,repeats:9})).policy;
  const x={history:1,repeats:6};
  const next=propose(old,vote(x));
  assert.equal(next.policy.rules.length,1);
  assert.equal(next.edits[0].kind,'replace');
  assert.equal(action(next.policy,x),'review');
  assert.equal(action(next.policy,{...x,repeats:9}),'review');
  assert.equal(action(next.policy,{...x,repeats:5}),'continue');
  assert.deepEqual(propose(old,[...vote(x),sample('conflict',{...x,repeats:7},'continue')]).edits,[]);
});

test('task balancing is duplicate-invariant and contradictory evidence cannot buy an edit',()=>{
  const x={failures:2};
  const parentExpected={policy:seed,edits:[]};
  assert.deepEqual(propose(seed,[]),parentExpected);
  assert.deepEqual(propose(seed,vote({})),parentExpected);
  const repeated=Array(1000).fill(sample('one',x,'compare',100));
  assert.deepEqual(propose(seed,repeated),parentExpected);
  assert.deepEqual(propose(seed,[...repeated,sample('two',x,'compare'),sample('other',x,'review')]),parentExpected);
  const data=[...vote(x,'compare'),sample('one',{checks:2},'continue',3)];
  const proposal=propose(seed,data);
  assert.equal(proposal.edits[0].gain,1.25);
  assert.deepEqual(propose(seed,[...data,...Array(1000).fill(data[0])]),proposal);
  assert.deepEqual(propose(seed,[...data,...Array(1000).fill(data[2])]),proposal);
  assert.deepEqual(propose(seed,[sample('one',x),sample('two',x,'review',0)]),parentExpected);
});

test('runtime constraints protect progress and mandatory reviews during induction',()=>{
  for (const [x,label] of [
    [{progress:1,inspections:4},'compare'],
    [{baselineReview:1,checks:1},'continue'],
    [{baselineReview:1,periodic:1,refuted:1,checks:1},'continue'],
    [{checks:3,alternatives:0},'revisit']
  ]) assert.deepEqual(propose(seed,vote(x,label)).edits,[]);
  const x={checks:4,alternatives:2};
  const revisit=propose(seed,vote(x,'revisit'));
  assert.equal(action(revisit.policy,x),'revisit');
  assert.equal(action(revisit.policy,{...x,alternatives:0}),'continue');
  const y={baselineReview:1,periodic:1,progress:1};
  const defer=propose(seed,vote(y,'continue'));
  assert.equal(action(defer.policy,y),'continue');
  assert.equal(action(defer.policy,{...y,refuted:1}),'review');
});

test('reject foreign features, impossible measurements and unsupported actions',()=>{
  for (const row of [sample('one',{filename:'leak'}),sample('one',{repeats:-1}),
    sample('one',{checks:1.5}),sample('one',{alternatives:100}),sample('one',{},'stop'),
    sample('one',{},'review',Infinity),sample(' ',{})]) assert.throws(()=>propose(seed,[row]));
});
