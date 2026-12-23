import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import test from 'node:test';
import {choose,decide,checked,propose,receipt,reconsider,concluded} from './explore.mjs';

process.env.HLD_PLANNER_PROTOCOL='3';
const base=existsSync(new URL('./frozen_delta/full-task.mjs',import.meta.url))
  ? './frozen_delta/' : '../Delta_R52/src/';
const {FullTask}=await import(base+'full-task.mjs');
const scope='sha256:fixture';
const vote=(suitability,id)=>({suitability,reason:'inspect conversion',disposition:'retain',evidence_ids:[id]});
const prediction={
  axis:'target',alternative:'Parser produces an invalid input before conversion',basis:'E1',memory:'M1',
  tool:'read',locator:'parser.py',check:'Read the return type in parser.py',
  support:'Parser returns an integer',refute:'Parser returns a string',
  reason:'The conversion boundary depends on the type of parser output'
};
const features={rival:'ready',progress:'unknown',memory:'applicable'};
const rule=(action='contrast',preference={},at='opening')=>({domain:'swegym',at,
  rules:[{domain:'swegym',when:features,action,preference}]});

function fixture() {
  const full=new FullTask({semanticPlannerEnabled:true,explorationEnabled:true,
    semanticReconnaissanceSteps:1,semanticPlannerCooldown:4});
  const entry={full,policy:{state:{}}};
  const p=full.planner,s=p.state,events=[];
  const emit=(event,data)=>events.push({event,...data});
  function read(path,stdout) {
    const call={name:'read',callId:'call-'+full.state.evidenceNext,arguments:{path}};
    p.dispatch(call);
    const binding={...s.bindings[call.callId],callId:call.callId};
    const row=full.observeNative(call,{executed:true,complete:true,stdout,stderr:''},scope,scope,{},{},'fixture');
    return {row,binding};
  }
  full.state.taskGoal='Preserve integer types in conversion';
  read('converter.py','convert uses parser output');
  assert.equal(s.pending.kind,'initial');
  p.started(1);
  const route={hypothesis:'Conversion corrupts integers',target:'converter',mechanism:'fix conversion',
    steps:['inspect types','repair conversion'],progress_signal:'integer output',abandon_when:'invalid input',
    evidence_ids:['E1'],evaluation:vote(.9,'E1')};
  p.accept({task_model:{problem:'type mismatch',environment:'Python',unknowns:['parser return type']},
    new_routes:[route,{...route,hypothesis:prediction.alternative,target:'parser',
      mechanism:'repair parsing',evaluation:vote(.8,'E1')}],existing_evaluations:{},
    evidence_ids:['E1'],reason:'Start with conversion'},full.state.evidence,1);
  full.memory.admit({kind:'finding',condition:'conversion uses parser',conclusion:'check the input type',
    evidence_ids:['E1']},full.state.evidence,['E1'],scope,{});
  return {entry,p,s,read,events,emit};
}

async function delivered(overrides={},pref={}) {
  const f=fixture();
  const d=decide(f.entry,rule('contrast',pref),true);
  const msg=await propose(f.entry,d,async()=>({...prediction,...overrides}),f.emit);
  assert.equal(f.s.r7.stage,'delivered');
  return {...f,d,msg};
}

test('only exact pre-fork state selects a rule and native fallback issues no extra request',async()=>{
  const model=rule('contrast',{axis:'target',memory:'apply',route:'reconsider'});
  assert.deepEqual(choose(model,'swegym',features),{action:'contrast',preference:model.rules[0].preference});
  assert.equal(choose(model,'appworld',features).action,'continue');
  assert.equal(choose(model,'swegym',{...features,rival:'deferred'}).action,'continue');
  assert.equal(choose(model,'swegym',{}).action,'continue');
  const {entry,p,s,emit,events}=fixture();
  const original=structuredClone(p.view());
  assert.equal(decide(entry,null,true),undefined);
  assert.equal(s.r7,undefined);
  const d=decide(entry,{...model,rules:[]},true);
  assert.equal(d.item.action,'continue');
  assert.equal(await propose(entry,d,()=>assert.fail('unexpected model call'),emit),undefined);
  reconsider(entry,20,false,emit);
  assert.deepEqual(p.view(),original);
  assert.deepEqual(events,[]);
});

test('context decision waits for eligible state, idle jobs and native repair completion',()=>{
  const {entry,p,s}=fixture(), model=rule('contrast',{},'context');
  assert.equal(decide(entry,model,true),undefined);
  entry.full.state.local={remaining:1};
  assert.equal(decide(entry,model,false),undefined);
  entry.full.state.local=null;
  p.queue('monitor_stalled',['E1']);
  assert.equal(decide(entry,model,false),undefined);
  s.pending=null;
  p.dispatch({name:'read',callId:'pending',arguments:{path:'parser.py'}});
  assert.equal(decide(entry,model,false),undefined);
  delete s.bindings.pending;
  const d=decide(entry,model,false);
  assert.deepEqual(d.item.features,features);
  assert.deepEqual(d.item.memories,[{id:'M1',decision:'apply'}]);
  assert.equal(d.item.rival,'D2');
  assert.equal(decide(entry,model,false),undefined);
});

test('explicit recheck binds the same conditional experience for the planner and solver',async()=>{
  const {entry,s,emit}=fixture();
  const d=decide(entry,rule('contrast',{memory:'recheck'}),true);
  let input;
  const message=await propose(entry,d,async(_,request)=>{input=request;return prediction;},emit);
  assert.equal(input.context.memories[0].decision,'recheck');
  assert.equal(s.r7.trial.memory.decision,'recheck');
  assert.match(message,/check the input type/);
  assert.doesNotMatch(message,/"decision":"apply"/);
});

test('deepen and contrast reject invented IDs, equivalent predictions and unavailable evidence',()=>{
  const {entry}=fixture();
  const d=decide(entry,rule(),true);
  assert.deepEqual(checked(prediction,d).memory,{id:'M1',decision:'apply'});
  for (const bad of [{basis:'E2'},{basis:'R1'},{memory:'M3'},{locator:'bash'},
    {tool:'edit'},{alternative:' converter '},{alternative:null},{refute:prediction.support.toUpperCase()}]) {
    assert.equal(checked({...prediction,...bad},d),undefined);
  }
  const deep=decide(fixture().entry,rule('deepen'),true);
  assert.equal(checked(prediction,deep),undefined);
  assert.equal(checked({...prediction,alternative:null},deep).alternative,null);
});

test('abstention is not a plan failure or automatic retry, transport failures remain visible',async()=>{
  const {entry,emit,s,events}=fixture();
  const d=decide(entry,rule(),true);
  await propose(entry,d,async()=>({abstain:true}),emit);
  await propose(entry,d,()=>assert.fail('retried'),emit);
  assert.equal(events.length,1);
  assert.equal(events[0].event,'r7_abstained');
  assert.equal(s.pending,null);
  const f=fixture();
  await assert.rejects(propose(f.entry,decide(f.entry,rule(),true),async()=>{throw Error('transport');},f.emit),/transport/);
  assert.deepEqual(f.events,[]);
});

const binding={callId:'action',revision:1,route:'D1'};
const row={callId:'action',semanticRoute:'D1',id:'E2',tool:'read',command:'read {"path":"parser.py"}',
  before:scope,after:scope,executed:true,complete:true};

test('route, revision, call and completion all bind a unique post-anchor receipt',async()=>{
  const {s,emit,events}=await delivered();
  for (const bad of [{route:'D2'},{callId:'other'},{revision:2}])receipt(s,{...binding,...bad},row,emit);
  for (const bad of [{semanticRoute:'D2'},{id:'E1'},{callId:'other'},{nativeToolError:true},{timedOut:true},
    {executed:false},{aborted:true},{signal:'SIGTERM'},{complete:false},{jobStage:'launch'}]) {
    receipt(s,binding,{...row,...bad},emit);
  }
  assert.equal(s.r7.seen,0);
  receipt(s,binding,row,emit);
  receipt(s,binding,row,emit);
  assert.equal(s.r7.stage,'observed');
  assert.equal(events.filter(x=>x.event==='r7_observed').length,1);
});

test('replayed receipts cannot exhaust the window, and argument keys cannot satisfy a locator',async()=>{
  const {s,emit}=await delivered({locator:'path'});
  for(let i=0;i<3;i++)receipt(s,binding,row,emit);
  assert.equal(s.r7.stage,'delivered');
  assert.equal(s.r7.seen,1);
  receipt(s,{...binding,callId:'next'},{...row,id:'E3',callId:'next',command:'read {"path":"path.py"}'},emit);
  assert.equal(s.r7.stage,'observed');
});

test('a workspace change invalidates the prediction without queuing a review',async()=>{
  const {s,emit,entry}=await delivered();
  receipt(s,binding,{...row,after:'sha256:changed'},emit);
  reconsider(entry,20,false,emit);
  assert.equal(s.r7.stage,'workspace_changed');
  assert.equal(s.pending,null);
});

test('three distinct irrelevant receipts expire the check, restoring a duplicate is inert',async()=>{
  const {s,emit}=await delivered();
  for(const [id,callId] of [['E2','a'],['E2','b'],['E3','a'],['E4','c'],['E5','d']]) {
    receipt(s,{...binding,callId},{...row,callId,id,command:'read {"path":"unrelated.py"}'},emit);
  }
  assert.equal(s.r7.seen,3);
  assert.equal(s.r7.stage,'unmatched');
});

test('a real native receipt and a linked planner verdict complete the exploration turn',async()=>{
  const {entry,s,p,read,emit,events}=await delivered();
  const observed=read('parser.py','return str(value)');
  // Patched deployment routes this receipt during observeNative. Offline, connect
  // the very same bound receipt explicitly. An already observed ID is inert.
  receipt(s,observed.binding,observed.row,emit);
  assert.equal(s.r7.stage,'observed');
  reconsider(entry,2,false,emit);
  reconsider(entry,10,true,emit);
  assert.equal(s.pending,null);
  reconsider(entry,10,false,emit);
  assert.equal(s.pending.r7.observation,'E2');
  assert.equal(s.active,'D1');
  assert.ok(p.due(10));
  p.started(10);
  const answer={new_routes:[],existing_evaluations:{D1:vote(.2,'E2'),D2:vote(.9,'E2')},
    contrast:{dimension:'target',reason:'Parser output is already text'},reason:'Inspect parser',
    evidence_ids:['E2'],r7_verdict:{evidence:'E2',result:'refute',reason:'Input was converted to text'}};
  p.accept(answer,entry.full.state.evidence,10);
  concluded(s,answer,emit);
  concluded(s,answer,emit);
  assert.equal(s.active,'D2');
  assert.equal(s.r7.stage,'closed');
  const decisions=events.filter(x=>x.event==='r7_route_decision');
  assert.equal(decisions.length,1);
  assert.equal(decisions[0].action,'switch');
  assert.equal(decisions[0].result,'refute');
});

test('native planner keeps authority, an unrelated verdict is excluded from feedback',async()=>{
  const {entry,s,p,read,emit,events}=await delivered();
  const observed=read('parser.py','return int(value)');
  receipt(s,observed.binding,observed.row,emit);
  reconsider(entry,10,false,emit);
  p.started(10);
  const answer={new_routes:[],existing_evaluations:{D1:vote(.9,'E2'),D2:vote(.3,'E2')},
    reason:'The parser returns integers',evidence_ids:['E2'],
    r7_verdict:{evidence:'E1',result:'support',reason:'different observation'}};
  p.accept(answer,entry.full.state.evidence,10);
  concluded(s,answer,emit);
  const choice=events.find(x=>x.event==='r7_route_decision');
  assert.equal(choice.action,'stay');
  assert.equal(choice.result,'unreported');
  assert.equal(choice.reason,null);
});

test('an already observed receipt cannot be rebound to a changed task scope',async()=>{
  const {entry,s,read,emit}=await delivered();
  const observed=read('parser.py','return str(value)');
  receipt(s,observed.binding,observed.row,emit);
  entry.full.state.scope='sha256:changed';
  reconsider(entry,10,false,emit);
  assert.equal(s.r7.stage,'expired');
  assert.equal(s.pending,null);
});
