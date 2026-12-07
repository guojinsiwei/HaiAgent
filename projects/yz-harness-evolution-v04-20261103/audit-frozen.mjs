// Frozen real contexts only: no model calls, GUI actions, future observations,
// policy learning, or task-success inference. Policy injection below is an
// explicit counterfactual on a cloned historical checkpoint, not live resume.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import {SUZController as Baseline} from '../yz-harness-evolution-v02-20261103/real-test-20261103/baseline-evidence/baseline/yz_source/src/controller.mjs';
import {SUZController as Candidate} from './yz_source/src/controller.mjs';
import {BASE_POLICY,policyId} from './yz_source/src/harness-policy.mjs';
import {sha256 as sha} from './lib/feedback.mjs';
import {sourceLock} from './lib/source-lock.mjs';

const root=path.dirname(fileURLToPath(import.meta.url));
const initialSourceLock=sourceLock(root);
const fixtures=path.resolve(root,'../yz-harness-evolution-v02-20261103/real-test-20261103/fixtures');
const out=path.resolve(root,process.argv[2]??'artifacts/frozen-audit');
if(fs.existsSync(out))throw Error('retain prior audit; choose a fresh output directory');
fs.mkdirSync(out,{recursive:true});
const read=p=>JSON.parse(fs.readFileSync(p));
const combined={schema_version:1,memory:'condition_relevance',information:'route_relevance'};
function config(cfg,original,policy,mode) {
  const state=structuredClone(original);
  let harnessEvolution=null;
  if(policy) {
    harnessEvolution={schema_version:1,mode,policy_id:policyId(policy),policy};
    state.harnessEvolution=structuredClone(harnessEvolution);
  }
  return {taskId:state.taskId,instruction:state.instruction,state,
    hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,
    structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,
    goalPolicyV061:cfg.goal_policy_v061??false,
    contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},
    semanticCompletionAudit:cfg.semantic_completion_audit??false,activeVerification:cfg.active_verification??true,
    adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,
    monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8,harnessEvolution};
}
const rows=[],manifest=[];
for(const name of fs.readdirSync(fixtures).sort()) {
  const folder=path.join(fixtures,name),state=read(path.join(folder,'controller.json')),cfg=read(path.join(folder,'config.json'));
  const freeze=read(path.join(folder,'freeze.json'));
  for(const [rel,expected] of Object.entries(freeze.files))assert.equal(sha(fs.readFileSync(path.join(folder,rel))),expected,`${name}/${rel} drift`);
  manifest.push({name,freeze_sha256:sha(fs.readFileSync(path.join(folder,'freeze.json'))),
    controller_sha256:sha(fs.readFileSync(path.join(folder,'controller.json'))),source:folder});
  const frames=[...state.frames,...(state.transientFrames??[])].map(f=>({...f,
    base64:fs.readFileSync(path.join(folder,'frames',f.id+'.png')).toString('base64')}));
  for(const [role,stage] of [['solver',null],['planner',null],['monitor',null],['critic','verify'],['planner','contract']]) {
    const build=(Class,policy=null,mode=null)=>{const c=new Class(config(cfg,state,policy,mode));c.restoreFrames(frames);return c;};
    const controllers=[build(Baseline),build(Candidate),build(Candidate,BASE_POLICY,'enforce'),
      build(Candidate,combined,'shadow'),build(Candidate,combined,'enforce')];
    const names=['baseline','off','native_enforce','combined_shadow','combined_enforce'];
    const schedules=controllers.map(c=>c.schedule());
    for(const value of schedules.slice(1))assert.deepEqual(value,schedules[0],`${name} schedule changed`);
    const before=controllers.map(c=>c.snapshot());
    const contexts=controllers.map(c=>c.context(role,stage));
    for(const i of [1,2,3])assert.deepEqual(contexts[i],contexts[0],`${name} ${names[i]} ${role}/${stage}`);
    const managed=cfg.structured_context&&['solver','planner'].includes(role)&&stage!=='contract';
    if(!managed)assert.deepEqual(contexts[4],contexts[0],`${name} unmanaged ${role}/${stage}`);
    assert.deepEqual(contexts[4].images,contexts[0].images,`${name} images ${role}/${stage}`);
    for(const key of ['original_task','obligations','recovery_items','verification','hld_controls','route_execution','frame_id',
      'diagnosis','completion_audit','loop_candidate','previous_error'])
      assert.deepEqual(contexts[4].payload[key],contexts[0].payload[key],`${name} protected payload ${key}`);
    assert.deepEqual(contexts[4].payload.planner?.active_route,contexts[0].payload.planner?.active_route,
      `${name} active route changed`);
    for(const memory of contexts[4].payload.memory??[]) {
      const record=before[4].memory?.items.find(m=>m.id===memory.id);
      assert.ok(record,`${name} memory invented`);
      const original=controllers[4].controls?controllers[4].controls.memoryView(record,controllers[4]):record;
      for(const key of ['condition','conclusion','evidence_ids','status','disputed'])
        assert.deepEqual(memory[key],original[key],`${name} memory content ${key}`);
    }
    for(const [i,c] of controllers.entries())for(const field of ['evidence','transitions','memory','obligations','goalIssues','recoveryItems','verification','routeExecution'])
      assert.deepEqual(c.snapshot()[field],before[i][field],`${name} ${names[i]} archive changed: ${field}`);
    const decision=controllers[4].state.events.findLast(e=>e.type==='harness_evolution_decision');
    rows.push({fixture:name,role,stage,baseline_request_sha256:sha(JSON.stringify(contexts[0])),
      candidate_request_sha256:sha(JSON.stringify(contexts[4])),off_equal:true,native_enforce_equal:true,
      combined_shadow_equal:true,combined_enforce_changed:JSON.stringify(contexts[4])!==JSON.stringify(contexts[0]),
      memory_changed:managed?decision?.memory_changed??false:false,
      information_changed:managed?decision?.information_changed??false:false,
      scheduling_equal:true,archives_unchanged:true,images_equal:true,images:contexts[0].images.length});
  }
}
assert.equal(sourceLock(root).sha256,initialSourceLock.sha256,'source changed during audit; rerun with stable sources');
const result={fixture_count:manifest.length,comparisons:rows.length,all_passed:true,model_calls:0,gui_actions:0,
  changed_contexts:rows.filter(r=>r.combined_enforce_changed).length,
  changed_memory_contexts:rows.filter(r=>r.memory_changed).length,
  changed_information_contexts:rows.filter(r=>r.information_changed).length,
  source_lock:initialSourceLock,
  scope:'Frozen real context construction with explicit cloned-checkpoint counterfactual policy injection; no model, learning-quality or task-success claim.',rows};
fs.writeFileSync(path.join(out,'inputs.json'),JSON.stringify(manifest,null,2));
fs.writeFileSync(path.join(out,'results.json'),JSON.stringify(result,null,2));
console.log(JSON.stringify({fixtures:manifest.length,comparisons:rows.length,changed_contexts:result.changed_contexts,
  changed_memory_contexts:result.changed_memory_contexts,changed_information_contexts:result.changed_information_contexts,passed:true}));
