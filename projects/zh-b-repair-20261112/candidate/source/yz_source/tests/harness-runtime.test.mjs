import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {BASE_POLICY,policyId} from '../src/harness-policy.mjs';
import {rankHarnessMemories,organizeHarnessInformation} from '../src/harness-context.mjs';
import {reserveMemories,solverContext} from '../src/gui-context.mjs';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {summarizeSnapshot} from '../../lib/feedback.mjs';
import {PolicyRegistry} from '../../lib/registry.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const full={schema_version:1,memory:'condition_relevance',information:'route_relevance'};
const cfg=(policy=full,mode='enforce')=>({schema_version:1,policy,policy_id:policyId(policy),mode});
const options={taskId:'synthetic-harness-runtime',instruction:'Save the report document in the editor',
  structuredContext:true,adaptiveRecovery:true};
function start(config=null,extra={}) {
  const c=new SUZController({...options,...extra,harnessEvolution:config});
  c.observe({base64});c.context('planner');
  c.apply('planner',{task_model:{problem:options.instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Save the report document in the editor',mechanism:'Inspect report save menu',target:'editor',
      steps:['inspect save menu','check report filename'],progress_signal:'report filename visible',abandon_when:'dialog blocked',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'inspect report',evidence_ids:[]}],
    evidence_ids:[],reason:'report editor visible'});
  return c;
}
function action(c,status='unknown') {
  c.propose({actions:[`pyautogui.click(${20+c.state.step},20)`],description:'Inspect report document editor'});
  c.observe({base64,receipt:{status,publicMessage:'Screenshot returned without success confirmation'}});
}
function answer(c,outcome='ineffective',memories=[]) {
  const id=c.state.recent.at(-1);
  return {verdict:'uncertain',reason:'Report persistence unverified',evidence_ids:[id],memories,
    latest_action:{evidence_id:id,outcome,reason:'Supplied observations compared',next_step:'Inspect another control'}};
}
function monitor(c,outcome='ineffective',memories=[]) {
  c.context('monitor');c.apply('monitor',answer(c,outcome,memories));
}
function populate(c) {
  for(let n=1;n<=3;n++) {
    action(c);
    monitor(c,'uncertain',[{kind:'finding',conclusion:n===1?'Report note':'Save the report document in the editor inspect menu',
      condition:n===1?'Save report document editor menu':'Only when banana dialog is visible',
      operation:'Inspect',next_step:'Inspect',evidence_ids:[c.state.recent.at(-1)]}]);
  }
  return c;
}
function feedback(c){return c.state.events.filter(e=>e.type==='harness_evolution_feedback');}

test('native policy and shadow preserve all original role requests and scheduling',()=>{
  const runs=[null,cfg(BASE_POLICY),cfg(full,'shadow')].map(config=>populate(start(config)));
  for(const role of ['solver','planner','monitor','converter','critic']) {
    const requests=runs.map(c=>c.context(role));
    assert.deepEqual(requests[1],requests[0],role+' native');
    assert.deepEqual(requests[2],requests[0],role+' shadow');
  }
  assert.deepEqual(runs[1].schedule(),runs[0].schedule());
  assert.deepEqual(runs[2].schedule(),runs[0].schedule());
});

test('conditional relevance changes production memory order while preserving content, images and archive',()=>{
  const native=populate(start()),evolved=populate(start(cfg()));
  const original=structuredClone(evolved.memory.state);
  const a=native.context('solver'),b=evolved.context('solver');
  assert.notDeepEqual(b.payload.memory.map(m=>m.id),a.payload.memory.map(m=>m.id));
  assert.deepEqual(b.images,a.images);
  assert.deepEqual(b.payload.memory.map(m=>m.id).sort(),a.payload.memory.map(m=>m.id).sort());
  for(const m of b.payload.memory)assert.deepEqual(m,a.payload.memory.find(row=>row.id===m.id));
  assert.deepEqual(evolved.memory.state,original);
  assert.equal(evolved.state.events.findLast(e=>e.type==='harness_evolution_decision').memory_changed,true);
});

test('budget-selected new memory keeps its real source row without changing screenshots',()=>{
  const runs=[populate(start()),populate(start(cfg({...full,information:'native'})))];
  for(const c of runs) {
    for(let n=0;n<4;n++){action(c);monitor(c,'uncertain');}
    const recalled=c.memory.recall(options.instruction+' Inspect report save menu','unknown:visual',{},4);
    const sizes=recalled.map(m=>reserveMemories([m],8000).usedChars);
    c.contextBudget={maxChars:24000,memoryChars:Math.max(512,...sizes)};
  }
  const [a,b]=runs.map(c=>c.context('solver'));
  assert.equal(a.payload.memory.length,1);assert.equal(b.payload.memory.length,1);
  assert.notEqual(a.payload.memory[0].id,b.payload.memory[0].id);
  assert.ok(!Object.hasOwn(a.payload.evidence,'E1'));
  assert.deepEqual(b.payload.evidence.E1,runs[1].state.evidence.E1);
  assert.deepEqual(b.images,a.images);
  assert.ok(runs[1].state.supplied.solver.evidence_ids.includes('E1'));
});

test('pinned and disputed records retain position and full conditional text',()=>{
  const rows=[{id:'M1',condition:'banana'},{id:'M2',condition:'banana',disputed:true},
    {id:'M3',condition:'report'},{id:'M4',condition:'report editor'}];
  const result=rankHarnessMemories(rows,full,'report editor',['M1']);
  assert.deepEqual(result.map(m=>m.id),['M1','M2','M4','M3']);
  assert.deepEqual(result[0],rows[0]);assert.deepEqual(result[1],rows[1]);
});

test('information relevance preserves current and route references without blanket recent protection',()=>{
  const structured={facts:[{text:'report target',frame_id:'F1',evidence_ids:['E1']},
    {text:'unrelated old',frame_id:'F2',evidence_ids:['E2']},
    {text:'recent unrelated',frame_id:'F3',evidence_ids:['E3']},
    {text:'current',frame_id:'F4',evidence_ids:['E4']}],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[]};
  const original=structuredClone(structured),output=organizeHarnessInformation(structured,full,'report target','F4',['E1']);
  assert.deepEqual(output.structured.facts.map(r=>r.frame_id),['F2','F3','F4','F1']);
  assert.equal(output.protectedStructured.facts.length,2);
  const payload={original_task:'x'.repeat(14000),obligations:[],planner:{},visual:{transitions:[]},memory:[],
    evidence:{E1:{text:'original route source'},E3:{text:'unrelated'},E4:{text:'current'}},feedback:[]};
  const final=solverContext(payload,output.structured,reserveMemories([],8000),{maxChars:12000,memoryChars:8000},output.protectedStructured);
  assert.deepEqual(final.structured_context.facts.map(r=>r.frame_id),['F4','F1']);
  assert.ok(final.evidence.E1);assert.equal(final.context_management.soft_overflow,true);
  assert.deepEqual(structured,original);
});

test('information-only policy reaches production Solver independently of memory policy',()=>{
  const runs=[start(),start(cfg({...full,memory:'native'}))];
  for(const c of runs)for(let n=1;n<=4;n++) {
    action(c);const ctx=c.context('converter');
    c.apply('converter',{current_state:{frame_id:c.state.current,app:'editor',surface:'report document',
      visible_facts:['Report editor visible'],unknowns:[]},
      transitions:Object.entries(ctx.payload.evidence).map(([id,e])=>({evidence_id:id,
        before_frame_id:e.frame_ids[0],after_frame_id:e.frame_ids[1],operation:'Inspect report editor',
        observed_changes:[id==='E1'?'report editor save menu':'unrelated settings pane'],unchanged:[],unknowns:[]})),
      segments:Object.keys(ctx.payload.evidence).map(id=>({summary:'Interface inspection',evidence_ids:[id]}))});
    monitor(c,'uncertain');
  }
  const before=runs.map(c=>structuredClone(c.guiContext.snapshot()));
  const [a,b]=runs.map(c=>c.context('solver'));
  assert.notDeepEqual(b.payload.structured_context.facts,a.payload.structured_context.facts);
  assert.deepEqual(b.payload.structured_context.facts.map(JSON.stringify).sort(),a.payload.structured_context.facts.map(JSON.stringify).sort());
  assert.deepEqual(b.payload.memory,a.payload.memory);assert.deepEqual(b.images,a.images);
  runs.forEach((c,i)=>assert.deepEqual(c.guiContext.snapshot(),before[i]));
  const decision=runs[1].state.events.findLast(e=>e.type==='harness_evolution_decision');
  assert.equal(decision.information_changed,true);assert.equal(decision.memory_changed,false);
});

test('feedback requires accepted complete execution, ignores uncertain/error and deduplicates evidence',()=>{
  const c=start(cfg());action(c);c.context('monitor');
  const bad=answer(c);bad.latest_action.evidence_id='E999';
  assert.throws(()=>c.apply('monitor',bad),/latest-action/);assert.equal(feedback(c).length,0);
  c.apply('monitor',answer(c,'uncertain'));assert.equal(feedback(c).length,0);
  action(c);monitor(c,'ineffective');
  assert.equal(feedback(c).length,1);assert.equal(feedback(c)[0].memory_failure,false);
  assert.equal(feedback(c)[0].causal_benefit_proven,false);
  monitor(c,'ineffective');assert.equal(feedback(c).length,1);
  action(c,'failure');monitor(c,'ineffective');assert.equal(feedback(c).length,1);
});

test('memory failure feedback requires an existing applied memory and accepted outcome',()=>{
  const c=populate(start(cfg()));
  c.planner.active().memory_use=[{id:c.memory.state.items[0].id,decision:'apply'}];
  action(c);monitor(c,'ineffective');
  assert.equal(feedback(c).at(-1).memory_failure,true);
  assert.equal(c.state.evidence[c.state.recent.at(-1)].receipt_status,'unknown');
});

test('checkpoint pins policy and mode, later tasks inherit policy without task-local data',()=>{
  const c=populate(start(cfg()));action(c);monitor(c);
  const snapshot=c.snapshot(),restored=new SUZController({...options,harnessEvolution:cfg(),state:structuredClone(snapshot)});
  restored.restoreFrames(snapshot.frames.map(f=>({...f,base64})));
  assert.deepEqual(restored.context('solver'),c.context('solver'));
  assert.throws(()=>new SUZController({...options,harnessEvolution:cfg(BASE_POLICY),state:structuredClone(snapshot)}),/pinned/);
  assert.throws(()=>new SUZController({...options,state:structuredClone(snapshot)}),/pinned/);
  assert.throws(()=>new SUZController({...options,harnessEvolution:cfg(full,'shadow'),state:structuredClone(snapshot)}),/pinned/);
  const next=start(cfg(),{taskId:'next-task'});
  assert.deepEqual(next.snapshot().harnessEvolution,snapshot.harnessEvolution);
  assert.equal(next.memory.state.items.length,0);assert.equal(feedback(next).length,0);
  assert.throws(()=>new SUZController({...options,harnessEvolution:cfg(),contextEvolution:{schema_version:1,mode:'shadow',min_samples:2}}),/exclusive/);
});

test('policy never enters Critic acceptance or Planner contract contexts',()=>{
  const flags={activeVerification:true,hldCritic:true,reliableEvidence:true,plannerContract:true};
  // Set contract mode after the synthetic ordinary planning setup.
  const a=populate(start(null,{...flags,plannerContract:false}));
  const b=populate(start(cfg(),{...flags,plannerContract:false}));
  for(const stage of ['verify','verdict','audit'])assert.deepEqual(b.context('critic',stage),a.context('critic',stage));
  a.plannerContract=b.plannerContract=true;
  assert.deepEqual(b.context('planner','contract'),a.context('planner','contract'));
});

test('native accepted feedback generates a registry candidate inherited by a fresh task without task data',t=>{
  // Entirely synthetic, isolated importer-contract test. The production_snapshot
  // label below is a fabricated attestation required to exercise proposal wiring;
  // these fixtures never become experiment evidence or enter a real registry.
  const temporaryRoot=fileURLToPath(new URL('../../.test-tmp/',import.meta.url));
  fs.mkdirSync(temporaryRoot,{recursive:true});
  const dir=fs.mkdtempSync(path.join(temporaryRoot,'runtime-registry-fixture-'));
  t.after(()=>{
    assert.ok(fs.realpathSync(dir).startsWith(fs.realpathSync(temporaryRoot)+path.sep));
    fs.rmSync(dir,{recursive:true,force:true});
  });
  const registry=new PolicyRegistry(path.join(dir,'registry'));
  const initial=registry.init(createHash('sha256').update('synthetic runtime integration fixture').digest('hex'));
  for(const taskId of ['synthetic-training-a','synthetic-training-b']) {
    const c=populate(start(cfg(BASE_POLICY),{taskId}));
    const ids=c.memory.state.items.map(m=>m.id),active=c.planner.active();
    c.planner.queue('route_window',c.state.recent.slice(-2));c.context('planner');
    c.apply('planner',{new_routes:[],evaluations:[{route_id:active.id,suitability:.9,disposition:'retain',
      reason:'Inspect report route',evidence_ids:[]}],evidence_ids:[],reason:'Retain report route',
      memory_review:ids.map((id,index)=>({ids:[id],decision:index===0?'apply':'recheck',
        observed_result:'Report editor inspected',applicability:'Condition checked against the current editor',
        reason:'Apply the report experience after checking the visible condition'}))});
    action(c);monitor(c,'ineffective');
    assert.equal(feedback(c).at(-1).memory_failure,true);
    const bytes=Buffer.from(JSON.stringify(c.snapshot()));
    assert.equal(summarizeSnapshot(bytes).provenance,'synthetic');
    const summary=summarizeSnapshot(bytes,'production_snapshot');
    assert.equal(summary.signals.memory_failures,1);
    registry.ingest(summary);
    if(taskId==='synthetic-training-a')assert.deepEqual(registry.propose(),[]);
  }
  const proposals=registry.propose();assert.equal(proposals.length,1);
  assert.deepEqual(proposals[0].policy,{schema_version:1,memory:'condition_relevance',information:'native'});
  assert.deepEqual(proposals[0].training_tasks,['synthetic-training-a','synthetic-training-b']);
  assert.equal(registry.read().active,initial.active,'candidate proposals do not activate themselves');
  assert.deepEqual(registry.read().reports,{},'no fabricated real-model validation or promotion');
  const next=start(cfg(proposals[0].policy),{taskId:'synthetic-candidate-new-task'});
  assert.equal(next.snapshot().harnessEvolution.policy_id,proposals[0].policy_id);
  assert.equal(next.memory.state.items.length,0);assert.deepEqual(next.state.evidence,{});
  assert.deepEqual(next.state.memoryOutcomes,[]);assert.equal(feedback(next).length,0);
});
