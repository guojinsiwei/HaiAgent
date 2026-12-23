import test from 'node:test';
import assert from 'node:assert/strict';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {evidenceMessage} from '../src/evidence-delivery.mjs';

const config={semanticPlannerEnabled:true,explorationEnabled:true,semanticMaxRoutes:4};
const targets=['report','index','worker'];
function select(planner,index) {
  const id='D'+(index+1),target=targets[index],old=planner.active();
  planner.queue(old?'monitor_stalled':'initial');
  const route={id,target,hypothesis:'missing '+target,mechanism:'verify '+target,steps:['check '+target,'repair output'],
    progress_signal:'verified '+target,abandon_when:'prior verification found',evidence_ids:[]};
  const evaluations=[...planner.state.routes,route].map(r=>({route_id:r.id,suitability:r.id===id ? .9 : .3,
    disposition:'retain',reason:'test a distinct target',evidence_ids:[]}));
  planner.accept({routes:[route],selected_route_id:id,evaluations,reason:'measure directly',evidence_ids:[],
    task_model:{problem:'repair',environment:'shell',unknowns:[]},
    contrast:{dimension:'target',previous:old?.target,next:target,reason:'independent deliverable'}}, {}, index);
}
function observe(p,id,tool,extras={}) {
  const callId='call-'+id;
  p.dispatch({callId,name:tool,arguments:{command:extras.command}});
  p.observe({id,callId,tool,complete:true,executed:true,key:tool,stdout:id,stderr:'',
    before:'sha256:zero',after:'sha256:zero',...extras});
}
function fresh(t,p=new SemanticPlanner(config)) {
  const prior=process.env.HLD_PLANNER_PROTOCOL;
  delete process.env.HLD_PLANNER_PROTOCOL;
  t.after(()=>{if(prior!==undefined)process.env.HLD_PLANNER_PROTOCOL=prior;});
  select(p,0);
  return p;
}
test('new direction provides a concrete first move, then grounds the read warning in current deliverables',t=>{
  const p=fresh(t);
  select(p,1);
  assert.equal(p.actionView().next,'check index');
  observe(p,'E1','read');
  observe(p,'E2','grep');
  const s={delivery:{missing:['stale','report.md']},dependencies:{stale:'file:1'},
    completion:{gaps:[{status:'closed',id:'G0'},{status:'open',id:'G1',next_step:'verify the index'}]}};
  const nudge=p.actionView(s);
  assert.equal(nudge.mode,'apply');
  assert.equal(nudge.missing,'report.md');
  assert.equal(nudge.route,'D2');
  s.dependencies['report.md']='file:2';
  assert.equal(p.actionView(s).next,'verify the index');
  assert.equal(p.before({name:'read'}),null);
  assert.equal(p.state.pending,null);
  observe(p,'E3','edit',{nativeToolError:true});
  assert.equal(p.actionView(s).mode,'apply');
  observe(p,'E4','edit',{after:'sha256:new'});
  assert.equal(p.actionView(s),undefined);
  const events=p.drain().filter(e=>e.event==='semantic_route_execution');
  assert.deepEqual(events.map(e=>e.kind),['inspect','inspect','incomplete','workspace_change']);
  assert.ok(events.every(e=>e.task_success===null&&e.revision===2));
});
test('alternating archive pages survive retention and restart, no new plan request or command block',t=>{
  const p=fresh(t);
  p.historyRead('E7',0,500);
  p.historyRead('E8',0,500);
  p.historyRead('E7',500,500);
  assert.equal(p.actionView().mode,'apply');
  p.queue('route_window');
  p.select('D1',5,{source:'planner'});
  const restored=new SemanticPlanner(config,structuredClone(p.state));
  restored.historyRead('E7',0,500);
  assert.equal(restored.actionView().mode,'repeat');
  assert.equal(restored.before({name:'edit'}),null);
  assert.equal(restored.state.calls,0);
  assert.equal(restored.state.pending,null);
  assert.equal(restored.active().executions,0);
  for(let i=10;i<70;i++)restored.historyRead('E'+i,0,500);
  assert.equal(restored.state.recentReads.length,24);
});
test('old work, pending jobs, internal review and declined calls never satisfy a new direction',t=>{
  const p=fresh(t);
  p.dispatch({callId:'prior',name:'edit'});
  select(p,1);
  p.observe({callId:'prior',id:'E1',tool:'edit',complete:true});
  p.dispatch({callId:'kz-critic-1',name:'bash',arguments:{command:'pytest'}});
  p.observe({callId:'kz-critic-1',id:'E2',tool:'bash',complete:true});
  p.observe({callId:'never-admitted',id:'E3',tool:'read',complete:true});
  observe(p,'E4','bash',{jobStage:'running'});
  assert.equal(p.actionView().mode,'start');
  assert.equal(p.state.execution.actions,0);
  p.observe({id:'E5',callId:'call-E4',tool:'bash',jobStage:'final',complete:true,category:'test',exitCode:1});
  assert.equal(p.actionView(),undefined);
  assert.equal(p.active().public_checks,0);
  assert.deepEqual(p.drain().filter(e=>e.event==='semantic_route_execution').map(e=>e.kind),['check']);
});
test('a repeated truncated read across a switch triggers a cue, changed content and scope do not',t=>{
  const p=fresh(t);
  const page={stdout:'piece',complete:false};
  observe(p,'E1','read',page);
  select(p,1);
  observe(p,'E2','read',page);
  assert.equal(p.actionView().mode,'repeat');
  observe(p,'E3','bash',{command:'make all'});
  observe(p,'E4','read',{...page,stdout:'different'});
  assert.equal(p.actionView(),undefined);
  select(p,2);
  observe(p,'E5','read',{...page,before:'sha256:new',after:'sha256:new'});
  assert.equal(p.actionView(),undefined);
});
test('the Solver receives a route cue via the full panel and its later delta, then drops stale guidance',t=>{
  const task=new FullTask(config),policy=new Policy(config),events=[];
  const session={surface:{nodes:[]},eventAt:i=>events[i],get seq(){return events.length;}};
  const entry={agent:{session}};
  const send=()=>{
    const msg=evidenceMessage(entry,task.panel(policy).text,payload=>({...payload,id:'msg'+events.length}));
    assert.ok(msg);
    session.surface.nodes.push(events.length);
    events.push({type:'user/message',data:msg,surfaceOp:'append'});
    return JSON.parse(msg.content[0].text.split('\n').at(-1));
  };
  fresh(t,task.planner);
  select(task.planner,1);
  assert.equal(send().route_action.next,'check index');
  const call={name:'read',arguments:{file_path:'index'},callId:'read-call'};
  task.planner.dispatch(call);
  task.observeNative(call,{complete:true,executed:true,stdout:'record',stderr:''},'sha256:a','sha256:a',{},{},'native DSH call read-call');
  task.planner.historyRead('E1',0,500);
  task.state.delivery={missing:['file.txt'],unverified:[]};
  const update=send();
  assert.equal(update.replace.route_action.mode,'apply');
  assert.equal(update.replace.route_action.missing,'file.txt');
  observe(task.planner,'E2','write',{after:'sha256:b'});
  assert.ok(send().remove.includes('route_action'));
});
