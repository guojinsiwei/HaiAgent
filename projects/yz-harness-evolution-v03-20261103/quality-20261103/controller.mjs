import fs from 'node:fs';import path from 'node:path';import readline from 'node:readline';import assert from 'node:assert/strict';import {pathToFileURL,fileURLToPath} from 'node:url';
const R=path.dirname(fileURLToPath(import.meta.url));const [mode,caseId,arm='A']=process.argv.slice(2);
const f=path.join(R,mode==='scan'?'probes':'fixtures',caseId),read=p=>JSON.parse(fs.readFileSync(p));
const cfg=read(path.join(f,'config.json')),state=read(path.join(f,'controller.json'));
process.env.HLD_PLANNER_PROTOCOL='2';
const C='/data/share/lizh639/gui-seed-selection-20261030';
const {SUZController:Native}=await import(pathToFileURL(path.join(C,'engineering-expanded-20261102/baseline/yz_source/src/controller.mjs')));
const {SUZController:New}=await import(pathToFileURL(path.join(R,'candidate/yz_source/src/controller.mjs')));
function build(a){const s=structuredClone(state);if(a==='A')delete s.contextEvolution;else s.contextEvolution.config.mode='enforce';
 const x=new (a==='A'?Native:New)({taskId:s.taskId,instruction:s.instruction,state:s,
 hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,
 structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,goalPolicyV061:cfg.goal_policy_v061??false,
 contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},semanticCompletionAudit:cfg.semantic_completion_audit??false,
 activeVerification:cfg.active_verification??true,adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8,
 ...(a==='B'?{contextEvolution:{schema_version:1,mode:'enforce',min_samples:2}}:{})});
 x.restoreFrames([...state.frames,...(state.transientFrames??[])].map(v=>({...v,base64:fs.readFileSync(path.join(f,'frames',v.id+'.png')).toString('base64')})));return x;
}
if(mode==='preview'||mode==='scan'){
 const a=build('A'),b=build('B'),ca=a.context('solver'),cb=b.context('solver');
 assert.deepEqual(ca.system,cb.system);assert.deepEqual(ca.images,cb.images);assert.deepEqual(a.schedule(),b.schedule());
 const guidance=read(path.join(f,'guidance.json')),expected=guidance.payload;
 // observation sync is attached by the existing Python role entry after context.
 if(expected.observation_sync){ca.payload.observation_sync=expected.observation_sync;cb.payload.observation_sync=expected.observation_sync;}
 if(expected.public_answer_contract){ca.payload.public_answer_contract=expected.public_answer_contract;cb.payload.public_answer_contract=expected.public_answer_contract;}
 // Compare the serialized JSON sent to Python/model; JS-only undefined keys
 // are omitted by the actual RPC transport.
 assert.deepEqual(JSON.parse(JSON.stringify(ca.payload)),expected);
 const normalize=p=>{const q=structuredClone(p);for(const k of ['memory','structured_context','context_management','evidence','memory_action_contract'])delete q[k];return q;};
 assert.deepEqual(normalize(ca.payload),normalize(cb.payload),'nonintervention content changed');
 assert.deepEqual([...ca.payload.memory].sort((x,y)=>x.id.localeCompare(y.id)),[...cb.payload.memory].sort((x,y)=>x.id.localeCompare(y.id)));
 for(const p of [ca.payload,cb.payload]){
  for(const [id,row] of Object.entries(p.evidence))assert.deepEqual(row,state.evidence[id]);
  assert.deepEqual(p.memory_action_contract.visible_ids,p.memory.map(m=>m.id));
  for(const key of ['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'])for(const row of p.structured_context[key]){
   const item={...row};delete item.current_frame_match;
   assert.ok(state.guiContext.structured[key].some(x=>JSON.stringify(x)===JSON.stringify(item)),'historical text changed');
  }
 }
 const out=path.join(R,'preflight',caseId);fs.mkdirSync(out,{recursive:true});
 fs.writeFileSync(path.join(out,'A-context.json'),JSON.stringify(ca));fs.writeFileSync(path.join(out,'B-context.json'),JSON.stringify(cb));
 const result={case:caseId,learner_revision:state.contextEvolution.revision,learned_profiles:b.contextEvolution.state.updates.at(-1)?.profiles??{},changed:JSON.stringify(ca.payload)!==JSON.stringify(cb.payload),images_equal:true,system_equal:true,nonintervention_equal:true,scheduling_equal:true,memory_order_A:ca.payload.memory.map(m=>m.id),memory_order_B:cb.payload.memory.map(m=>m.id)};
 fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}else{
 const c=build(arm);
 for await(const line of readline.createInterface({input:process.stdin}))try{
  const r=JSON.parse(line);let value;
  if(r.op==='snapshot')value=c.snapshot();else if(r.op==='context')value=c.context(r.role,r.stage);else if(r.op==='apply')value=c.apply(r.role,r.value,r.stage);else if(r.op==='error')value=c.roleError(r.role,r.reason);else if(r.op==='schedule')value=c.schedule();else if(r.op==='propose')value=c.propose(r.value);else if(r.op==='control')value=c.control(r.value);else throw Error('local frozen role boundary');
  process.stdout.write(JSON.stringify({ok:true,result:value??null})+'\n');
 }catch(e){process.stdout.write(JSON.stringify({ok:false,error:e.message})+'\n');}
}
