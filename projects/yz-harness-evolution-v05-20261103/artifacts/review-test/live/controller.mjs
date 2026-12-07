import fs from 'node:fs';import path from 'node:path';import readline from 'node:readline';import assert from 'node:assert/strict';import {fileURLToPath} from 'node:url';
import {SUZController} from './candidate/yz_source/src/controller.mjs';
import {experienceId,configId} from './candidate/yz_source/src/collaboration-experience.mjs';
const R=path.dirname(fileURLToPath(import.meta.url)),[mode,caseId,arm]=process.argv.slice(2);
const f=path.join(R,'fixtures',caseId),read=p=>JSON.parse(fs.readFileSync(p));
const cfg=read(path.join(f,'config.json')),state=read(path.join(f,'controller.json')),original=read(path.join(f,'guidance.json'));
process.env.HLD_PLANNER_PROTOCOL='2';
const content={condition:'A route depends on a prerequisite that has not been established in the current interface',avoid_when:'Current evidence already establishes the prerequisite and the requested result',lesson:'Expose missing prerequisites and preserve uncertainty between planning, action and progress review.',roles:{planner:'State the prerequisite and its visible check.',solver:'Check a relevant prerequisite before repeating an ineffective operation. Preserve the requested target. Do not infer task completion from remembered success.',monitor:'Report whether the prerequisite holds and what the actual action changed.'},signals:['california','search','hotel','report','find','review','booking','place','business','save','rating','task']};
const experience={id:experienceId(content),...content};
function build(a){const s=structuredClone(state);delete s.contextEvolution;delete s.harnessEvolution;
 const config=a==='B'?{schema_version:1,mode:'enforce',version_id:configId([experience]),experiences:[experience]}:null;
 if(config)s.collaborationEvolution=config;
 const c=new SUZController({taskId:s.taskId,instruction:s.instruction,state:s,collaborationEvolution:config,
 hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,reliableEvidence:cfg.reliable_evidence??false,structuredContext:cfg.structured_context??false,routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,goalPolicyV061:cfg.goal_policy_v061??false,
 contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},semanticCompletionAudit:cfg.semantic_completion_audit??false,activeVerification:cfg.active_verification??true,adaptiveRecovery:cfg.adaptive_recovery??false,routeFeedback:cfg.route_feedback??true,monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8});
 c.restoreFrames([...s.frames,...(s.transientFrames??[])].map(v=>({...v,base64:fs.readFileSync(path.join(f,'frames',v.id+'.png')).toString('base64')})));return c;}
if(mode==='preview'){
 const a=build('A'),b=build('B'),ca=a.context('solver'),cb=b.context('solver');
 for(const key of ['observation_sync','public_answer_contract'])if(original.payload[key]){ca.payload[key]=original.payload[key];cb.payload[key]=original.payload[key];}
 assert.deepEqual(JSON.parse(JSON.stringify(ca.payload)),original.payload);assert.deepEqual(ca.images,cb.images);assert.deepEqual(a.schedule(),b.schedule());
 const {collaboration,...native}=cb.payload;assert.deepEqual(native,ca.payload);assert.ok(collaboration?.experiences.length,'controlled advice did not match scene');
 const out=path.join(R,'preflight',caseId);fs.mkdirSync(out,{recursive:true});
 for(const [name,value] of [['A-context',ca],['B-context',cb],['experience',{provenance:'handcrafted_test_only',experience}]])fs.writeFileSync(path.join(out,name+'.json'),JSON.stringify(value));
 console.log(JSON.stringify({case:caseId,matched:true,images_equal:true,native_payload_equal:true}));
}else{const c=build(arm);for await(const line of readline.createInterface({input:process.stdin}))try{const r=JSON.parse(line);let value;
 if(r.op==='snapshot')value=c.snapshot();else if(r.op==='context')value=c.context(r.role,r.stage);else if(r.op==='apply')value=c.apply(r.role,r.value,r.stage);else if(r.op==='error')value=c.roleError(r.role,r.reason);else if(r.op==='schedule')value=c.schedule();else if(r.op==='propose')value=c.propose(r.value);else if(r.op==='control')value=c.control(r.value);else throw Error('frozen boundary');
 process.stdout.write(JSON.stringify({ok:true,result:value??null})+'\n');}catch(e){process.stdout.write(JSON.stringify({ok:false,error:e.message})+'\n');}}
