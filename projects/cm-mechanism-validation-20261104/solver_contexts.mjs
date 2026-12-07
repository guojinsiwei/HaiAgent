// Frozen contexts only: no observe, no GUI executor, no model client.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import readline from 'node:readline';
const [runtime,fixture,registry,out,serveArm]=process.argv.slice(2);
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const {SUZController}=await import(pathToFileURL(path.join(runtime,'yz_source/src/controller.mjs')));
const {validateCollaborationConfig}=await import(pathToFileURL(path.join(runtime,'yz_source/src/collaboration-experience.mjs')));
const {sourceLock}=await import(pathToFileURL(path.join(runtime,'lib/source-lock.mjs')));
process.env.HLD_PLANNER_PROTOCOL='2';
const store=read(path.join(registry,'experience-store.json'));
assert.equal(store.runtime_sha256,sourceLock(runtime).sha256);
const candidates=Object.values(store.versions).filter(v=>v.parent===store.active&&!v.quarantined);
assert.equal(candidates.length,1);
fs.mkdirSync(out,{recursive:true});
const cfg=read(path.join(fixture,'config.json')), original=read(path.join(fixture,'controller.json'));
const results=[],controllers=new Map();
for(const [arm,version] of [['baseline',store.versions[store.active]],['candidate',candidates[0]]]) {
  const state=structuredClone(original);delete state.contextEvolution;delete state.harnessEvolution;
  const collaborationEvolution=validateCollaborationConfig({schema_version:1,mode:'enforce',version_id:version.policy_id,experiences:version.experiences});
  state.collaborationEvolution=collaborationEvolution;
  const c=new SUZController({taskId:state.taskId,instruction:state.instruction,state,collaborationEvolution,
    hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,
    structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,
    goalPolicyV061:cfg.goal_policy_v061??false,contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},
    semanticCompletionAudit:cfg.semantic_completion_audit??false,activeVerification:cfg.active_verification??true,
    adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,
    monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8});
  c.restoreFrames([...state.frames,...(state.transientFrames??[])].map(f=>({...f,base64:fs.readFileSync(path.join(fixture,'frames',f.id+'.png')).toString('base64')})));
  const context=c.context('solver');
  controllers.set(arm,c);
  fs.writeFileSync(path.join(out,arm+'-context.json'),JSON.stringify(context));
  const exposure=c.snapshot().collaboration.exposures.solver;
  results.push({arm,experience_ids:exposure.experience_ids,query:exposure.retrieval_query,extra_context_chars:exposure.extra_context_chars});
}
fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({runtime_sha256:store.runtime_sha256,results,model_calls:0,gui_actions:0},null,2));
if(!serveArm)console.log(JSON.stringify(results.map(({arm,experience_ids,extra_context_chars})=>({arm,experience_ids,extra_context_chars}))));
else {
  assert.ok(controllers.has(serveArm));const c=controllers.get(serveArm);
  for await(const line of readline.createInterface({input:process.stdin})) {
    try {
      const r=JSON.parse(line);let value;
      if(r.op==='snapshot')value=c.snapshot();
      else if(r.op==='context'&&r.role==='solver')value=c.context('solver');
      else if(r.op==='propose')value=c.propose(r.value);
      else if(r.op==='control')value=c.control(r.value);
      else throw Error('Frozen Solver boundary; observation and other role calls forbidden');
      process.stdout.write(JSON.stringify({ok:true,result:value??null})+'\n');
    }catch(error){process.stdout.write(JSON.stringify({ok:false,error:error.message})+'\n');}
  }
}
