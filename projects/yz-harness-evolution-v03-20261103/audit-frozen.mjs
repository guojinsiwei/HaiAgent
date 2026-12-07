// Real frozen inputs, zero model/GUI calls. Validates transport invariants only.
import fs from 'node:fs';import path from 'node:path';import assert from 'node:assert/strict';
import {SUZController as Baseline} from '../yz-harness-evolution-v02-20261103/real-test-20261103/baseline-evidence/baseline/yz_source/src/controller.mjs';
import {SUZController as Candidate} from './yz_source/src/controller.mjs';
import {root,sha,sourceLock} from './cli.mjs';
const fixtures=path.resolve(root,'../yz-harness-evolution-v02-20261103/real-test-20261103/fixtures');
const out=path.resolve(root,process.argv[2]??'artifacts/frozen-context-audit');if(fs.existsSync(out))throw Error('retain prior run; choose a fresh audit directory');fs.mkdirSync(out,{recursive:true});
const read=p=>JSON.parse(fs.readFileSync(p));
function config(cfg,state,mode){return {taskId:state.taskId,instruction:state.instruction,state:structuredClone(state),
 hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,
 structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,
 goalPolicyV061:cfg.goal_policy_v061??false,contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},
 semanticCompletionAudit:cfg.semantic_completion_audit??false,activeVerification:cfg.active_verification??true,
 adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,
 monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8,
 ...(mode?{contextEvolution:{schema_version:1,mode,min_samples:2}}:{})};}
const rows=[],manifest=[];
for(const name of fs.readdirSync(fixtures).sort()){
 const folder=path.join(fixtures,name),state=read(path.join(folder,'controller.json')),cfg=read(path.join(folder,'config.json'));
 const freeze=read(path.join(folder,'freeze.json'));
 for(const [rel,expected] of Object.entries(freeze.files)){const raw=fs.readFileSync(path.join(folder,rel));assert.equal(sha(raw),expected,`${name}/${rel} drift`);}
 manifest.push({name,freeze_sha256:sha(fs.readFileSync(path.join(folder,'freeze.json'))),controller_sha256:sha(fs.readFileSync(path.join(folder,'controller.json'))),source:folder});
 const frames=[...state.frames,...(state.transientFrames??[])].map(f=>({...f,base64:fs.readFileSync(path.join(folder,'frames',f.id+'.png')).toString('base64')}));
 for(const [role,stage] of [['solver',null],['planner',null],['monitor',null],['critic','verify'],['planner','contract']]){
  const build=(Class,mode)=>{const c=new Class(config(cfg,state,mode));c.restoreFrames(frames);return c;};
  const b=build(Baseline),off=build(Candidate),shadow=build(Candidate,'shadow'),enforce=build(Candidate,'enforce');
  const schedules=[b,off,shadow,enforce].map(c=>c.schedule());for(const s of schedules.slice(1))assert.deepEqual(s,schedules[0]);
  const before=[b,off,shadow,enforce].map(c=>c.snapshot());
  const contexts=[b,off,shadow,enforce].map(c=>c.context(role,stage));
  assert.deepEqual(contexts[1],contexts[0],`${name} off ${role}/${stage}`);
  assert.deepEqual(contexts[2],contexts[0],`${name} shadow ${role}/${stage}`);
  // A fresh learner must not change inputs before obtaining feedback.
  assert.deepEqual(contexts[3],contexts[0],`${name} untrained enforce ${role}/${stage}`);
  for(const [i,c] of [b,off,shadow,enforce].entries())for(const field of ['evidence','transitions','memory','obligations','goalIssues','recoveryItems','verification','routeExecution'])assert.deepEqual(c.snapshot()[field],before[i][field],`${name} archive changed: ${field}`);
  rows.push({fixture:name,role,stage,baseline_request_sha256:sha(JSON.stringify(contexts[0])),off_equal:true,shadow_equal:true,untrained_enforce_equal:true,scheduling_equal:true,archives_unchanged:true,images:contexts[0].images.length});
 }
}
const result={fixture_count:manifest.length,comparisons:rows.length,all_passed:true,model_calls:0,gui_actions:0,source_lock:sourceLock(path.join(root,'yz_source')),scope:'Frozen real context construction only. No learned-quality or task-success claim.',rows};
fs.writeFileSync(path.join(out,'inputs.json'),JSON.stringify(manifest,null,2));fs.writeFileSync(path.join(out,'results.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({fixtures:manifest.length,comparisons:rows.length,passed:true}));
