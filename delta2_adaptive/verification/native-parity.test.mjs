import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';

const frozen = '../../HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/source';

async function exercise(src, root) {
  const {FullTask} = await import(src + '/full-task.mjs');
  const {Policy, configuration} = await import(src + '/policy.mjs');
  const {installFull} = await import(src + '/full-integration.mjs');
  const config = configuration({semanticPlannerEnabled:true, monitorEnabled:false});
  const full = new FullTask(config);
  const entry = {id:'same-session', full, policy:new Policy(config)};
  const requests = [];
  const evaluation = {suitability:0.8, disposition:'retain', reason:'Check a public requirement', evidence_ids:[]};
  full.state.taskGoal = 'Implement a CSV parser that preserves the header.';
  full.state.route = {provider:'offline',model:'fixture'};
  const ctx = {
    on() {}, tools:{register() {}},
    llm:{async *stream({system,messages,tools,model,sessionId}) {
      requests.push({system,messages,tools,model,sessionId});
      const first = requests.length === 1;
      const reply = {
        task_model:{problem:'Missing header',environment:'CSV file',unknowns:[]},
        reason:'Check the observed header', evidence_ids:[],
        new_routes:first ? [{
          hypothesis:'The parser skips the first row',mechanism:'Trace the parser',
          target:'CSV header',steps:['Inspect the reader','Verify the header'],
          progress_signal:'Header present',abandon_when:'Reader returns the header',evidence_ids:[],evaluation
        }] : [],
        existing_evaluations:first ? {} : {D1:evaluation}
      };
      yield {type:'block-end',block:{type:'text',text:JSON.stringify(reply)}};
      yield {type:'finish',reason:{kind:'stop'}};
    }}
  };
  const hooks = installFull(ctx,{input:{},root,stateFor:()=>entry,entries:new Map(),persist() {}});
  full.planner.queue('initial',[]);
  const step = {agent:{},messages:[],signal:new AbortController().signal};
  await hooks.beforeStep(step);
  assert.equal(full.planner.state.active,'D1',full.planner.state.lastError);
  for (let i=1; i<=config.semanticRouteWindow; i++) {
    const callId = 'tool-'+i;
    full.planner.dispatch({callId,name:'read',arguments:{file_path:'file-'+i}});
    const row = {id:'E'+i,callId,tool:'read',complete:true,executed:true,stdout:'row '+i};
    full.state.evidence[row.id]=row;
    full.planner.observe(row);
    full.clock.state.steps++;
  }
  await hooks.beforeStep(step);
  assert.equal(full.planner.state.revision,2,full.planner.state.lastError);
  assert.equal(requests.length,2);
  return {requests,modelFacingState:full.planner.view(),actions:full.planner.state.history};
}

test('disabled timing preserves frozen Delta planner inputs and choices for initial and periodic review',async () => {
  await using dir = await mkdtempDisposable(path.join(tmpdir(),'delta-timing-parity-'));
  const saved = process.env.HLD_PLANNER_PROTOCOL;
  process.env.HLD_PLANNER_PROTOCOL='3';
  try {
    const expected=await exercise(frozen,dir.path);
    const observed=await exercise('../src',dir.path);
    assert.deepEqual(observed,expected);
  } finally {
    if(saved===undefined)delete process.env.HLD_PLANNER_PROTOCOL;
    else process.env.HLD_PLANNER_PROTOCOL=saved;
  }
});
