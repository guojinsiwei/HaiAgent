import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {advanceReceiptWindow} from '../src/route-receipts.mjs';
import {observeDiagnostics} from '../src/diagnostic-feedback.mjs';

const fixture=JSON.parse(readFileSync(new URL('fixtures/renamed-diagnostics.json',import.meta.url)));
const base=fixture.rows.at(-2),files=base.dependenciesAfter;
function proposal(name,i) {
  return {name:'bash',callId:'trace-'+i,arguments:{...base.arguments,command:base.command.replaceAll(fixture.repeat.names[0],name)}};
}
function observe(full,policy,call,id) {
  full.state.evidenceNext=Number(id.slice(1));
  full.planner.dispatch(call);
  full.observe(call,{...base,arguments:call.arguments,command:call.arguments.command},base.before,base.after,files,files,policy,id);
}

test('132 recorded renames use the production permission path and keep repair and intentional measurements reachable',()=>{
  const full=new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy=new Policy();
  full.planner.state.phase='solving';
  full.state.dependencies=files;
  const redirects=[],executions=[];
  for(const [i,name] of fixture.repeat.names.entries()) {
    const n=173+i,call=proposal(name,n);
    const decision=full.before(call,policy,base.before,files);
    if(!decision.allowed) {
      assert.equal(decision.reason,'route_check_repeated');
      redirects.push(n);
    } else {
      observe(full,policy,call,'E'+n);executions.push(n);
    }
  }
  assert.equal(fixture.repeat.names.length,132);
  assert.equal(redirects[0],179);
  assert.equal(executions.length,12);
  assert.equal(redirects.length,120);
  const next=proposal('new-sample.py',305), guard=full.planner.state.receiptGuard;
  assert.equal(full.before({name:'edit',callId:'edit',arguments:{file_path:'/app/image.c'}},policy,base.after,files).allowed,true);
  assert.equal(full.planner.before(next,base.after,full.routeObligation(),null,{...files,'image.c':'file:'+'1'.repeat(64)}),null);
  policy.state.pending={tool:'bash',arguments:next.arguments,strategy_adjustment:'Obtain a fresh sample to measure independent variability.',evidence_ids:[guard.ids.at(-1)]};
  assert.equal(full.before(next,policy,base.after,files).allowed,true);
});

test('unknown inputs, different script text, filename-sensitive programs and changed stdout do not share a renamed family',()=>{
  const make=(row,rewrite,extra={})=>{
    const cmd=rewrite(row.command);
    return {...row,...extra,arguments:{...row.arguments,command:cmd},command:cmd};
  };
  const before=fixture.rows.at(-2),after=fixture.rows.at(-1);
  for(const adapt of [
    r=>make(r,c=>c.replace('/app/image.ppm','/untracked/input')),
    r=>make(r,c=>c.replace("'rb'","'wb'")),
    r=>make(r,c=>c.replace("print(y,None)","print(__file__)")),
    r=>make(r,c=>c.replace('def px','import os\ndef px')),
    r=>make(r,c=>c.replace('def px','eval("1+2")\ndef px')),
    r=>({...r,dependenciesBefore:{},dependenciesAfter:{}})
  ]) {
    const first=advanceReceiptWindow(null,adapt(before));
    assert.ok((advanceReceiptWindow(first,adapt(after))?.count??0)<=1);
  }
  const first=advanceReceiptWindow(null,before);
  assert.equal(advanceReceiptWindow(first,make(after,c=>c.replace('1430','1432'))).count,1);
  assert.equal(advanceReceiptWindow(first,{...after,rawHashes:{...after.rawHashes,stdout:'a'.repeat(64)}}).count,1);
});

test('E59 exposes the changed score expression before the next action with scoped negative controls',()=>{
  const task=new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy=new Policy();
  const feed=(r,stdout=r.stdout,command=r.command)=>{
    const row={...r,stdout,complete:true,executed:true,exitCode:0,tool:'bash',before:base.before,after:base.after,category:'result'};
    task.state.evidence[row.id]=row;task.state.evidenceNext=Number(row.id.slice(1))+1;
    observeDiagnostics(task,{name:'bash',callId:r.id,arguments:{command}},row);
  };
  const [original,variant]=fixture.rows;
  feed(original);
  assert.equal(task.panel(policy).result.score_definition_change,undefined);
  feed(variant);
  const diff=task.panel(policy).result.score_definition_change;
  assert.deepEqual([diff.prior,diff.current,diff.prior_expression,diff.current_expression],['E40','E59','num/(na*nb)','1-math.sqrt(num/den)']);
  feed(original);
  assert.equal(task.state.scoreDefinitionChange,undefined);
  feed(variant,variant.stdout,variant.command.replaceAll('image.ppm','other.ppm'));
  assert.equal(task.state.scoreDefinitionChange,undefined);
});
