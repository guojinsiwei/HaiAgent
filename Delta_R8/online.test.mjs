import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import test from 'node:test';
import {choose,decide,propose,receipt,reconsider,concluded} from './online.mjs';

process.env.HLD_PLANNER_PROTOCOL='3';
const base=existsSync(new URL('./frozen_delta/full-task.mjs',import.meta.url))
  ? './frozen_delta/' : '../Delta_R52/src/';
const {FullTask}=await import(base+'full-task.mjs');
const scope='sha256:fixture';
const vote=(suitability,id)=>({suitability,reason:'inspect conversion',disposition:'retain',evidence_ids:[id]});
const prediction={
  axis:'target',alternative:'Parser produces an invalid input before conversion',basis:'E2',memory:'M1',
  tool:'read',locator:'parser.py',check:'Read the return type in parser.py',
  support:'Parser returns an integer',refute:'Parser returns a string',
  reason:'M1 suggests checking the type at the boundary before changing the converter'
};
const features={rival:'ready',progress:'unknown',memory:'applicable'};
const config=(arm='contrast',rules=[])=>({domain:'swegym',at:'context',arm,rules});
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
  read('README','This library includes converter and parser');
  p.started(1);
  const route={hypothesis:'Conversion corrupts integers',target:'converter',mechanism:'fix conversion',
    steps:['inspect types','repair conversion'],progress_signal:'integer output',abandon_when:'invalid input',
    evidence_ids:['E1'],evaluation:vote(.9,'E1')};
  p.accept({task_model:{problem:'type mismatch',environment:'Python',unknowns:['parser return type']},
    new_routes:[route,{...route,hypothesis:prediction.alternative,target:'parser',
      mechanism:'repair parsing',evaluation:vote(.8,'E1')}],existing_evaluations:{},
    evidence_ids:['E1'],reason:'Start with conversion'},full.state.evidence,1);
  function learn() {
    full.memory.admit({kind:'finding',condition:'conversion uses parser',conclusion:'check the input type',
      evidence_ids:['E2']},full.state.evidence,['E2'],scope,{});
  }
  return {entry,p,s,read,events,emit,learn};
}
function ready() {
  const f=fixture();
  f.read('converter.py','convert uses parser output');
  f.learn();
  return f;
}

test('opening and empty memory never trigger, a later matched finding can',()=>{
  const {entry,s,p,read,learn}=fixture();
  assert.equal(decide(entry,config(),true),undefined);
  assert.equal(decide(entry,config(),false),undefined);
  read('converter.py','convert uses parser output');
  for(let i=0;i<2;i++)assert.equal(decide(entry,config(),false),undefined);
  assert.equal(p.events.filter(x=>x.event==='r8_deferred'&&x.reason==='no_memory').length,1);
  learn();
  assert.equal(decide(entry,config(),true),undefined);
  const d=decide(entry,config(),false);
  assert.equal(d.item.anchor,'E2');
  assert.deepEqual(d.item.features,features);
  assert.deepEqual(d.item.memories,[{id:'M1',decision:'apply'}]);
  assert.equal(s.active,'D1');
  assert.equal(decide(entry,config('deepen'),false),undefined);
});

test('same pre-action view across all arms including silent Continue and exact learned fallback',async()=>{
  const hashes=new Set();
  const rules=[{domain:'swegym',when:features,action:'contrast',preference:{}}];
  for(const arm of ['continue','deepen','contrast','learned']){
    const {entry,emit}=ready();
    const d=decide(entry,config(arm,rules),false);
    hashes.add(d.item.contextHash);
    assert.equal(d.item.action,arm==='learned'?'contrast':arm);
    if(arm==='continue')assert.equal(await propose(entry,d,assert.fail,emit),undefined);
    assert.equal(decide(entry,config(),false),undefined);
  }
  assert.equal(hashes.size,1);
  assert.equal(choose(config('learned',rules),{...features,memory:'recheck'}).action,'continue');
  assert.equal(choose({...config('learned',rules),domain:'appworld'},features).action,'continue');
  assert.throws(()=>choose(config('invalid'),features));
  assert.throws(()=>choose({...config(),at:'opening'},features));
});

test('rejected experience, unknown workspace, pending jobs and repair stay native',()=>{
  for(const alter of [
    f=>f.p.active().memory_use=[{id:'M1',decision:'reject'}],
    f=>f.entry.full.state.scope='unknown',
    f=>f.entry.full.state.local={remaining:1},
    f=>f.entry.full.state.pendingRollback='C1',
    f=>f.entry.full.state.submissionMissing=true,
    f=>f.entry.full.state.evidence.E2.complete=false,
    f=>f.entry.full.state.evidence.E2.callId='kz-critic-a',
    f=>f.entry.policy.state.pending={},
    f=>f.entry.full.jobs.active=()=>['pending']
  ]){
    const f=ready();
    alter(f);
    assert.equal(decide(f.entry,config(),false),undefined);
    assert.equal(f.s.r7,undefined);
    assert.equal(f.s.active,'D1');
  }
});

test('public checks, fresh assessments and stale assessments are distinguished',()=>{
  for(const [outcome,verdict,id,expected,source] of [
    [{checkStatus:'public_check_passed'},'stalled','E2','advancing','receipt'],
    [{failureObserved:true},'progress','E2','blocked','receipt'],
    [{},'stalled','E2','blocked','monitor'],
    [{},'progress','E2','advancing','monitor'],
    [{},'progress','E1','unknown','unknown']
  ]){
    const {entry,p}=ready();
    Object.assign(entry.full.state.evidence.E2,outcome);
    entry.full.state.monitor={scope,verdict,evidence_ids:[id]};
    p.active().memory_use=[{id:'M1',decision:'recheck'}];
    const {item}=decide(entry,config(),false);
    assert.deepEqual(item.features,{...features,memory:'recheck',progress:expected});
    assert.equal(item.progressSource,source);
  }
});

async function delivered(overrides={},arm='contrast'){
  const f=ready();
  const d=decide(f.entry,config(arm),false);
  const msg=await propose(f.entry,d,async(system,data)=>{
    assert.match(system,/recheck/);
    assert.equal(data.context.goal,f.entry.full.state.taskGoal);
    assert.equal(data.context.memories[0].id,'M1');
    assert.equal(data.context.rival.id,'D2');
    assert.equal(data.action,arm);
    return {...prediction,...overrides};
  },f.emit);
  assert.equal(f.s.r7.stage,'delivered');
  assert.match(msg,/Continue ordinary work/);
  return f;
}

test('links experience to an actual observation and leaves the route decision to the original planner',async()=>{
  const {entry,p,s,read,events,emit}=await delivered();
  const link=events.find(x=>x.event==='r8_memory_link');
  assert.deepEqual(link.source_ids,['E2']);
  assert.equal(link.assessment,'cited');
  const observed=read('parser.py','return str(value)');
  receipt(s,observed.binding,observed.row,emit);
  assert.equal(s.r7.stage,'observed');
  entry.full.state.local={remaining:1};
  reconsider(entry,10,false,emit);
  assert.equal(s.pending,null);
  entry.full.state.local=null;
  reconsider(entry,10,false,emit);
  assert.equal(s.pending.r7.observation,'E3');
  assert.equal(s.active,'D1');
  p.started(10);
  const answer={new_routes:[],existing_evaluations:{D1:vote(.2,'E3'),D2:vote(.9,'E3')},
    contrast:{dimension:'target',reason:'Parser output is already text'},reason:'Inspect parser',
    evidence_ids:['E3'],r7_verdict:{evidence:'E3',result:'refute',reason:'Input was converted to text'}};
  p.accept(answer,entry.full.state.evidence,10);
  concluded(s,answer,emit);
  assert.equal(s.active,'D2');
  assert.equal(s.r7.stage,'closed');
  assert.equal(events.find(x=>x.event==='r7_route_decision').action,'switch');
});

test('missing citation and unattended probe give no spurious memory or route attribution',async()=>{
  const {s,read,emit,events}=await delivered({alternative:null,memory:null},'deepen');
  assert.equal(events.find(x=>x.event==='r8_memory_link').assessment,'not_cited');
  for(let i=0;i<3;i++){
    const unrelated=read('notes'+i,'unrelated');
    receipt(s,unrelated.binding,unrelated.row,emit);
  }
  assert.equal(s.r7.stage,'unmatched');
  assert.equal(s.active,'D1');
  assert.equal(s.pending,null);
  assert.ok(!events.some(x=>x.event==='r7_route_decision'));
});
