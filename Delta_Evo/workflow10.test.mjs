import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync,existsSync} from 'node:fs';
import {executeWorkflow,signals} from './workflow10.mjs';
const {SemanticPlanner}=await import(existsSync('./native')?'./native/semantic-planner.mjs':'./.test-base/semantic-planner.mjs');
process.env.HLD_PLANNER_PROTOCOL='3';
const base={hypothesis:'incorrect decoding',mechanism:'change parser',target:'arguments',steps:['read','parse'],
  progress_signal:'decodes',abandon_when:'invalid',evidence_ids:[]};
const other={...base,viable:true,hypothesis:'Casing affects test',mechanism:'normalize unicode',reason:'reproduce'};
function setup(){
  const p=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticPlannerCooldown:4,semanticMaxRoutes:12});
  const s={evidence:{},scope:'sha256:aa',taskGoal:'fix',route:true,usage:{requests:10}};
  p.queue('initial');
  p.accept({new_routes:[{...base,evaluation:{disposition:'retain',suitability:1,reason:'e',evidence_ids:[]}}],
    task_model:{problem:'a',environment:'b',unknowns:[]},existing_evaluations:{},reason:'t',evidence_ids:[]},{},0);
  function act(i,changes={}){
    const callId='req'+i;
    p.dispatch({name:'read',callId});
    const r={id:'E'+i,executed:true,tool:'read',command:'a',key:'same',callId,before:s.scope,after:s.scope,complete:true,...changes};
    p.observe(r);s.evidence[r.id]=r;
  }
  for(let i=1;i<=5;i++)act(i);
  const entry={policy:{state:{}},full:{jobs:{active:()=>[]},memory:{recall:()=>[{id:'M1'}]},
    state:s,planner:p,goals:{view:()=>[]},notice(){}}};
  const log=[],calls=[];
  async function ask(_,ctx){
    calls.push(ctx.operation);
    return {challenge:{premise:'decode',test:'encoding'},decompose:{subgoal:'parse',acceptance:'utf8'},
      propose:other,compare:{distinct:true,viable:true,test:'uppercase',prefer:'alternative',reason:'better'},
      choose:{prefer:'alternative',reason:'better'}}[ctx.operation];
  }
  const run=(steps,clock=8,asker=ask)=>executeWorkflow(entry,{rules:[{when:['repeat'],steps}]},
    clock,400,asker,(k,v)=>log.push([k,v]));
  return {p,s,act,run,log,calls,entry,ask};
}
test('generated operations change native route, receive tools and trigger review',async()=>{
  const {run,p,act,s,calls,log}=setup();
  const ops=['decompose','challenge','propose','switch','execute_2','reassess'];
  assert(await run(ops));assert.equal(p.state.active,'D2');
  act(6);assert.equal(s.evidence.E6.semanticRoute,'D2');assert(await run(ops,9));
  act(7);assert.equal(await run(ops,10),false);
  assert.equal(p.state.pending.kind,'route_window');
  assert.deepEqual(calls,ops.slice(0,3));
  assert.equal(log.at(-1)[1].count,2);
});
test('invalid and duplicate proposals leave route and native review intact',async()=>{
  for(const reply of [{}, {...other,evidence_ids:['E999']}, {...other,...base}, {viable:false}]){
    const {run,p}=setup();p.queue('route_window');
    assert.equal(await run(['propose','switch','execute_4'],8,async()=>reply),false);
    assert.equal(p.state.active,'D1');assert.equal(p.state.pending.kind,'route_window');
  }
});
test('native urgency interrupts a running window',async()=>{
  const {p,run}=setup(),ops=['propose','switch','execute_6'];
  assert(await run(ops));p.queue('failed_check_loop');
  assert.equal(await run(ops,9),false);assert.equal(p.state.pending.kind,'failed_check_loop');
});
test('current can win choose, and comparative veto prevents a switch',async()=>{
  for (const viable of [true,false]){
    const {run,p,ask}=setup();
    assert.equal(await run(['propose','compare',viable?'choose':'switch','execute_4'],8,
      (text,ctx)=>ctx.operation==='compare'?{prefer:'current',viable,distinct:true,reason:'stronger',test:'x'}:ask(text,ctx)),viable);
    assert.equal(p.state.active,'D1');
  }
});
test('native wins when budget or background is constrained',async()=>{
  for(const k of ['budget','pending']){
    const {run,p,s,calls}=setup();
    if(k==='budget')s.usage.requests=398;else p.state.bindings.foo={route:'D1'};
    assert.equal(await run(['propose','switch','execute_2']),false);assert.equal(calls.length,0);
  }
});
if(process.env.CANDIDATES){
  const programs=JSON.parse(readFileSync(process.env.CANDIDATES)).candidates;
  for(const [i,c] of programs.entries())for(const [j,r] of c.rules.entries()){
    test('emitted program '+i+' rule '+j+' executes every selected operator',async()=>{
      const {run,p,calls}=setup();
      assert(await run(r.steps));assert.equal(p.state.active,'D2');
      const expected=r.steps.filter(x=>['challenge','decompose','propose','compare','choose'].includes(x)&&!(x==='choose'&&r.steps.includes('compare')));
      assert.deepEqual(calls,expected);
    });
  }
}
