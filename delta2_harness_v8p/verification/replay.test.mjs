import test from 'node:test';
import assert from 'node:assert/strict';
import {digest} from '../src/policy.mjs';
import {FEATURES,parsePolicy,seedPolicy} from '../src/evolved-policy.mjs';
import {examples,firstIntervention,loadWeakFeedback,opportunities,replay} from './replay.mjs';

const review=parsePolicy({...seedPolicy(),rules:[{action:'review',when:[{feature:'history',op:'gte',value:1}]}]});
function page(n) {
  return {id:'E1',offset:0,hash:digest('body'),chars:4,scope:'sha256:'+digest('workspace'),
    tools:n,request:n,call:digest(n),revision:1,clock:4,lastClock:4,actions:0,window:12,
    pending:false,unresolved:0,beforeNextTurn:true};
}

test('a decision sees only its prefix and a censored suffix cannot count as a false trigger',()=>{
  const prefix=[1,2,3,4].map(page);
  const unknown=firstIntervention(review,prefix);
  assert.equal(unknown.tool,4);
  assert.equal(unknown.outcome,'unknown');
  const more=firstIntervention(review,[...prefix,page(5),page(6)]);
  assert.equal(more.outcome,'repeatAhead');
  assert.equal(more.eligible,1);
  const stopped=firstIntervention(review,[...prefix,page(6)]);
  assert.equal(stopped.outcome,'noRepeatAhead');
  for(const v of [more,stopped]) {
    assert.equal(v.tool,unknown.tool);
    assert.deepEqual(v.features,unknown.features);
  }
  assert.equal(firstIntervention(seedPolicy(),[...prefix,page(5)]).outcome,'missedRepeat');
});

test('the history gate respects cooldown, revision, pending work, scope, tool continuity and real turn boundaries',()=>{
  const prefix=[1,2,3].map(page);
  assert.equal([...opportunities(prefix)].length,0);
  for (const mod of [{scope:'unknown'},{revision:2},{pending:true},{unresolved:1},{beforeNextTurn:false},
                     {tools:5},{request:3},{actions:12},{offset:1},{hash:digest('changed')}]){
    assert.equal([...opportunities([...prefix,{...page(4),...mod}])].length,0,JSON.stringify(mod));
  }
});

test('a session of uninterrupted reads gives a single vote before observing its suffix',()=>{
  const trace={task:'fixture',steps:[1,2,3,4,5,6,10,11,12,13,16].map(page)};
  assert.deepEqual(examples(trace).map(r=>r.preferred),['contrast','continue']);
  assert.deepEqual(examples(trace,{allPrefixes:true}).map(r=>r.preferred),
    ['contrast','contrast','continue','continue']);
});

test('the cold-start export keeps weak labels separate from the bounded decision features',()=>{
  const data=loadWeakFeedback();
  assert.equal(data.proposalOnly,true);
  assert.equal(data.promotable,false);
  assert.equal(data.tasks.length,9);
  assert.equal(new Set(data.samples.map(s=>s.task)).size,5);
  assert.deepEqual(new Set(data.samples.map(s=>s.preferred)),new Set(['continue','contrast']));
  for(const row of data.samples) {
    assert.deepEqual(Object.keys(row).sort(),['features','preferred','task']);
    assert.deepEqual(Object.keys(row.features).sort(),Object.keys(FEATURES).sort());
    assert.ok(Object.values(row.features).every(Number.isSafeInteger));
  }
});

test('each fold starts empty, carries previous edits, and excludes all runs of the held-out task',()=>{
  const report=replay();
  assert.equal(report.modelCalls,0);
  assert.equal(report.promotable,false);
  assert.equal(report.primaryFirstTracePerTask.traces,9);
  assert.equal(report.secondaryAllTraces.traces,17);
  assert.equal(report.pageCount,653);
  const all=report.folds.map(f=>f.heldOut);
  const journals=report.folds.flatMap(f=>f.results.map(t=>t.journal));
  assert.equal(new Set(journals).size,17);
  assert.ok(report.weakLabels.positive<report.allPrefixesControl.weakLabels.positive);
  assert.deepEqual(report.fixedThresholdControls.map(c=>c.threshold),[2,3,5]);
  for (const control of report.fixedThresholdControls) {
    assert.equal(control.primaryFirstTracePerTask.traces,report.taskCount);
    assert.equal(control.secondaryAllTraces.traces,report.traceCount);
    for(const difference of control.differentTiming) assert.notEqual(difference.evolvedTool,difference.fixedTool);
  }
  for (const fold of [...report.folds,...report.allPrefixesControl.folds]) {
    assert.deepEqual(fold.rounds.flatMap(r=>r.batch),all.filter(t=>t!==fold.heldOut));
    let id=digest(seedPolicy());
    for (const round of fold.rounds) {
      assert.equal(round.parent,id);
      id=round.candidate;
    }
    assert.equal(id,digest(parsePolicy({...seedPolicy(),rules:fold.proposedRules})));
  }
});
