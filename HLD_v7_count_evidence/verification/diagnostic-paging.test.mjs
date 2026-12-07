import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {scratchFollowup} from '../src/diagnostic-feedback.mjs';

const fixture=JSON.parse(readFileSync(new URL('./fixtures/stalled-trace-pages.json',import.meta.url)));
function scenario() {
  const evidence={};
  const change=structuredClone(fixture.change);
  for(const [id,semanticRoute,command] of fixture.pages.slice(0,-1)) {
    evidence[id]={id,semanticRoute,arguments:{command},tool:'bash',executed:true,complete:true,exitCode:0,
      goalContext:change.trigger.handoff.obligation,before:fixture.scope,after:fixture.scope};
  }
  const [id,,command]=fixture.pages.at(-1);
  const task={state:{evidenceNext:Number(id.slice(1)),evidence}, routeObligation:()=> 'G1@1',
    planner:{enabled:true,state:{history:[change],active:change.to},active:()=>({steps:['Use the repaired producer.']})}};
  return {task,change,evidence,call:{name:'bash',arguments:{command}}};
}

test('after the archived stall and switch, continuing distinct output pages receives the selected check once',()=>{
  const {task,change,call}=scenario();
  assert.equal(new Set(fixture.pages.map(page=>page[3])).size,fixture.pages.length);
  const prompt=scratchFollowup(task,call,fixture.scope);
  assert.equal(prompt.reason,'continued_diagnostic_paging');
  assert.equal(prompt.next_check,change.trigger.handoff.next_check);
  assert.deepEqual(prompt.evidence_ids,['E40','E51']);
  assert.equal(prompt.executed,false);
  assert.equal(scratchFollowup(task,call,fixture.scope),null);
});

test('ordinary browsing, targeted reads, fresh inputs, stale reviews and new proofs remain available',()=>{
  for(const mutate of [
    ({call})=>{call.arguments.command="sed -n '740,770p' /app/source.txt";},
    ({call})=>{call.arguments.command=call.arguments.command.replace('740,770','4000,4030');},
    ({call})=>{call.arguments.command=call.arguments.command.replace('dtrace','other-producer');},
    ({call})=>{call.arguments.command=call.arguments.command.replace('a.comp','other-input');},
    ({call})=>{call.arguments.workdir='/sandbox';},
    ({call})=>{call.arguments.run_in_background=true;},
    ({change})=>{change.trigger.kind='route_window';},
    ({change})=>{change.source='fallback_last_evaluation';},
    ({change})=>{change.to=change.from;},
    ({change})=>{change.trigger.handoff.evidence_ids=['E3','E40'];},
    ({task})=>{task.routeObligation=()=> 'G2@1';},
    ({evidence})=>{evidence.E52.goalProofs=[{goal_id:'G1'}];},
    ({evidence})=>{evidence.E52.after='sha256:changed';},
    ({evidence})=>{evidence.E55.complete=false;},
    ({evidence})=>{evidence.E55.semanticRoute='D13';},
  ]) {
    const s=scenario();mutate(s);
    assert.equal(scratchFollowup(s.task,s.call,fixture.scope),null,mutate.toString());
  }
});
