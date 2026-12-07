import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {buildContext,fitContext} from '../src/structured-context.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {compactionRequest,recordCompactionFinish} from '../src/compaction-request.mjs';
import {compactRolePayload} from '../src/compact-roles.mjs';

const corpus=fileURLToPath(new URL('../verification/recent-trajectory-audit-20261202/corpus/',import.meta.url));
const manifest=JSON.parse(fs.readFileSync(path.join(corpus,'manifest.json'),'utf8'));
for(const trial of manifest.trials.filter(t=>t.kind==='jobs'&&t.row?.arm==='hld-new'))test(`context: real ${trial.task} retains observations and fits 8K`,()=>{
  const dir=path.join(corpus,trial.relative,'agent/live/kz');
  const cp=fs.readdirSync(dir).filter(f=>f.endsWith('.json')).map(f=>JSON.parse(fs.readFileSync(path.join(dir,f),'utf8'))).find(x=>x.full);
  const config={semanticPlannerEnabled:true,shellReceipts:true};
  const task=new FullTask(config,cp.full),policy=new Policy(config,cp.state);
  const saved=JSON.stringify({evidence:task.state.evidence,structured:task.context.state,goals:task.goals.state,completion:task.completion.state});
  const panel=buildContext(task,policy,8000,2000);
  assert.ok(panel.text.length<=8000,`${panel.text.length} chars`);
  assert.ok(panel.result.evidence.length>=2,'recent receipts retained');
  assert.ok(panel.result.evidence.at(-1).stdout||panel.result.evidence.at(-1).stderr||panel.result.evidence.at(-1).command);
  assert.equal(panel.result.evidence.at(-1).id,Object.values(task.state.evidence).at(-1).id);
  assert.equal(panel.result.completion.open_gap_count,task.completion.open().length);
  assert.deepEqual(panel.result.task.canonicalInstruction,cp.full.taskInstruction);
  assert.equal(JSON.stringify({evidence:task.state.evidence,structured:task.context.state,goals:task.goals.state,completion:task.completion.state}),saved);
  assert.deepEqual(task.state.visibleEvidence,[...new Set([...panel.result.evidence.map(r=>r.id),...(task.state.retrievedEvidence??[]).filter(id=>task.state.evidence[id])])]);
  assert.deepEqual(task.state.visibleMemories,panel.result.memories.map(r=>r.id));
});

function extreme(){return {task:{originalGoalRef:'/app/TASK.md',canonicalInstruction:{path:'/app/TASK.md',sha256:'abc'}},
  evidence:[{id:'E1',command:'python check.py',stdout:'OBSERVED boundary error '+('x'.repeat(10000)),complete:true,exitCode:1,clean:false}],
  structured:{facts:[],unresolved_issues:[{text:'The required model file is missing',evidence_ids:['E1']}],incomplete_plans:[],analysis_and_conclusions:[]},
  subgoals:{active:'G1',goals:[{id:'G1',title:'Produce required model',status:'needs_work',depends_on:[]}],focus:{title:'Produce required model',targets:['model.bin']}},
  completion:{status:'repair_pending',gaps:[{id:'Gap-1',status:'open',detail:'Missing output model',next_step:'Save the trained model'}]},
  exploration:{active:true,results:[{id:'XE1',evidence_id:'E1',status:'refuted',applicability:'historical_conditions_recheck',evidence:{metric:'model_present',value:false},next_use:'Produce the missing model before verification',semantic_verified:false,task_success:null}]},
  delivery:{missing:['model.bin'],unverified:[]},
  semantic_planner:{active_route:{id:'D1',hypothesis:'h'.repeat(10000),mechanism:'m'.repeat(10000),steps:['s'.repeat(50000)]},alternatives:Array.from({length:100},(_,i)=>({id:`D${i+2}`,hypothesis:'h'.repeat(10000)}))},
  memories:Array.from({length:100},(_,i)=>({id:`M${i}`,conclusion:'c'.repeat(5000),condition:'d'.repeat(5000)})),
  memory_action_contract:{required:true}};}
test('context: huge routes yield to evidence, delivery and unresolved obligation',()=>{
  const input=extreme(),before=JSON.stringify(input),out=fitContext(input,8000);
  assert.ok(JSON.stringify(out).length<=8000);
  assert.equal(out.evidence[0].id,'E1');assert.match(out.evidence[0].stdout,/OBSERVED/);
  assert.equal(out.completion.gaps[0].id,'Gap-1');assert.deepEqual(out.delivery.missing,['model.bin']);
  assert.equal(out.structured.unresolved_issues.length,1);assert.equal(out.subgoals.active,'G1');
  assert.equal(out.memory_action_contract.required,true);assert.equal(JSON.stringify(input),before);
  assert.equal(out.exploration.results[0].status,'refuted');assert.deepEqual(out.exploration.results[0].evidence,input.exploration.results[0].evidence);
});
test('context: practical small budget fits; impossible budget explicitly retains original instruction',()=>{
  const input=extreme();assert.ok(JSON.stringify(fitContext(input,2000)).length<=2000);
  input.task.canonicalInstruction.text='Original unabridged task '.repeat(500);
  const out=fitContext(input,2000);
  assert.deepEqual(out.task,input.task);assert.equal(out.evidence[0].id,'E1');
  assert.match(out.displayOmissions.budget_overrun,/exceeds/);
});
test('compaction: ordinary calls and original request are unchanged, bounded instruction added only to compaction',()=>{
  const options={sessionId:'a',provider:'p',model:'m',purpose:'compaction',maxTokens:4096,messages:[{role:'user',content:[{type:'text',text:'original instruction'}]}]};
  const before=JSON.stringify(options),state={};
  const adjusted=compactionRequest(options,state);
  assert.equal(adjusted.options.maxTokens,4096);assert.equal(JSON.stringify(options),before);
  assert.match(adjusted.options.messages.at(-1).content.at(-1).text,/1000 words/);
  const solver={...options,purpose:'solver'};assert.equal(compactionRequest(solver,state).options,solver);
});
test('compaction: settled known truncation alone raises next cap and survives JSON snapshot',()=>{
  const options={sessionId:'a',provider:'p',model:'m',purpose:'compaction',maxTokens:4096,messages:[]},state={};
  assert.equal(recordCompactionFinish(state,options,{kind:'max-tokens'}),false);
  assert.equal(compactionRequest(options,state).options.maxTokens,4096);
  assert.equal(recordCompactionFinish(state,options,{kind:'max-tokens'},{settled:true}),true);
  const restored=JSON.parse(JSON.stringify(state)),next=compactionRequest(options,restored);
  assert.equal(next.options.maxTokens,8192);assert.match(next.options.messages.at(-1).content[0].text,/600 words/);
  assert.equal(compactionRequest({...options,sessionId:'b'},restored).options.maxTokens,4096);
  assert.equal(compactionRequest(options,restored,6144).options.maxTokens,6144);
  recordCompactionFinish(restored,next.options,{kind:'stop'},{settled:true});
  assert.equal(compactionRequest(options,restored).options.maxTokens,4096);
});
test('auxiliary compact views preserve requirements, exact receipts and unresolved obligations',()=>{
  const payload={task:'original task',task_partial:true,requirement_catalog:[{id:'R1',quote:'mandatory tail requirement'}],
    evidence:{E1:{stdout:'exact evidence'}},progress_accounting:'verbose',progress_criteria:'verbose',
    panel:{completion:{status:'repair_pending',gaps:[{id:'Gap-1'}]},structured:{unresolved_issues:[{text:'model missing',evidence_ids:['E1']}]}}};
  const out=compactRolePayload('monitor',payload);
  assert.deepEqual(out.requirement_catalog,payload.requirement_catalog);assert.equal(out.evidence,payload.evidence);
  assert.deepEqual(out.working_state.completion,payload.panel.completion);
  assert.deepEqual(out.working_state.unresolved_issues,payload.panel.structured.unresolved_issues);
});
