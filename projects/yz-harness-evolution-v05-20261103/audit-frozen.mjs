// Real frozen inputs; handcrafted advice checks plumbing only. Zero model/GUI calls.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import {SUZController as Baseline} from '../yz-harness-evolution-v04-20261103/yz_source/src/controller.mjs';
import {SUZController as Candidate} from './yz_source/src/controller.mjs';
import {experienceId,configId} from './yz_source/src/collaboration-experience.mjs';
import {sha256 as sha} from './lib/feedback.mjs';
import {sourceLock} from './lib/source-lock.mjs';

const root=path.dirname(fileURLToPath(import.meta.url)),lock=sourceLock(root);
const fixtures=path.resolve(root,'../yz-harness-evolution-v02-20261103/real-test-20261103/fixtures');
const out=path.resolve(root,process.argv[2]??'artifacts/frozen-audit');
if(fs.existsSync(out))throw Error('choose a fresh output directory');
fs.mkdirSync(out,{recursive:true});
const read=p=>JSON.parse(fs.readFileSync(p));
const content={condition:'When an operation depends on an unverified interface prerequisite',
  avoid_when:'The current observation already establishes the prerequisite and result',
  lesson:'State the prerequisite, check it in the current interface, and pass the observed result between roles.',
  roles:{planner:'Make the prerequisite and a visible progress check explicit in the selected route.',
    solver:'Inspect the prerequisite before repeating an ineffective operation; return a concrete observation.',
    monitor:'Separate an unmet prerequisite from an ineffective action and pass the distinction back to planning.'},
  signals:['save','document','login','report','search','calendar','recipe','sport','brightness','booking','post','task']};
const example={id:experienceId(content),...content};
function configuration(cfg,original,mode=null) {
  const state=structuredClone(original);
  delete state.contextEvolution;delete state.harnessEvolution;
  const collaborationEvolution=mode?{schema_version:1,mode,version_id:configId([example]),experiences:[example]}:null;
  if(mode)state.collaborationEvolution=structuredClone(collaborationEvolution);
  return {taskId:state.taskId,instruction:state.instruction,state,
    hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,
    structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,
    goalPolicyV061:cfg.goal_policy_v061??false,contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},
    semanticCompletionAudit:cfg.semantic_completion_audit??false,activeVerification:cfg.active_verification??true,
    adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,
    monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8,collaborationEvolution};
}
const rows=[],inputs=[];
for(const name of fs.readdirSync(fixtures).sort()) {
  const folder=path.join(fixtures,name),state=read(path.join(folder,'controller.json')),cfg=read(path.join(folder,'config.json'));
  const freeze=read(path.join(folder,'freeze.json'));
  for(const [rel,expected] of Object.entries(freeze.files))assert.equal(sha(fs.readFileSync(path.join(folder,rel))),expected,`${name}/${rel} changed`);
  inputs.push({name,source:folder,controller_sha256:sha(fs.readFileSync(path.join(folder,'controller.json'))),
    freeze_sha256:sha(fs.readFileSync(path.join(folder,'freeze.json')))});
  const frames=[...state.frames,...(state.transientFrames??[])].map(f=>({...f,
    base64:fs.readFileSync(path.join(folder,'frames',f.id+'.png')).toString('base64')}));
  for(const [role,stage] of [['solver',null],['planner',null],['monitor',null],['critic','verify'],['planner','contract']]) {
    const build=(Class,mode=null)=>{const c=new Class(configuration(cfg,state,mode));c.restoreFrames(frames);return c;};
    const runs=[build(Baseline),build(Candidate),build(Candidate,'shadow'),build(Candidate,'enforce')];
    const schedules=runs.map(c=>c.schedule()),before=runs.map(c=>c.snapshot()),contexts=runs.map(c=>c.context(role,stage));
    for(const value of schedules.slice(1))assert.deepEqual(value,schedules[0],`${name} schedule`);
    assert.deepEqual(contexts[1],contexts[0],`${name} off ${role}/${stage}`);
    assert.deepEqual(contexts[2],contexts[0],`${name} shadow ${role}/${stage}`);
    assert.deepEqual(contexts[3].images,contexts[0].images,`${name} images`);
    const {collaboration,...rest}=contexts[3].payload;
    assert.deepEqual(rest,contexts[0].payload,`${name} protected native payload ${role}/${stage}`);
    if(role==='critic'||stage==='contract')assert.deepEqual(contexts[3],contexts[0],`${name} immutable gate/contract`);
    for(const [i,c] of runs.entries())for(const field of ['evidence','transitions','memory','obligations','goalIssues','recoveryItems','verification','routeExecution'])
      assert.deepEqual(c.snapshot()[field],before[i][field],`${name} archive ${field}`);
    rows.push({fixture:name,role,stage,baseline_sha256:sha(JSON.stringify(contexts[0])),candidate_sha256:sha(JSON.stringify(contexts[3])),
      off_equal:true,shadow_equal:true,images_equal:true,native_payload_equal:true,archives_preserved:true,schedule_equal:true,
      delivered_experiences:collaboration?.experiences.length??0,added_chars:JSON.stringify(contexts[3].payload).length-JSON.stringify(contexts[0].payload).length});
  }
}
assert.equal(sourceLock(root).sha256,lock.sha256,'source changed during audit');
const result={scope:'Frozen context construction with handcrafted synthetic advice, not learned effectiveness or real-model 大嗨 validation.',
  source_lock:lock.sha256,fixtures:inputs.length,comparisons:rows.length,model_calls:0,gui_actions:0,all_passed:true,
  advice_delivered_contexts:rows.filter(r=>r.delivered_experiences>0).length,max_added_payload_chars:Math.max(...rows.map(r=>r.added_chars)),rows};
fs.writeFileSync(path.join(out,'inputs.json'),JSON.stringify(inputs,null,2));
fs.writeFileSync(path.join(out,'example-experience.json'),JSON.stringify({provenance:'handcrafted_synthetic',example},null,2));
fs.writeFileSync(path.join(out,'results.json'),JSON.stringify(result,null,2));
console.log(JSON.stringify({...result,rows:undefined}));
