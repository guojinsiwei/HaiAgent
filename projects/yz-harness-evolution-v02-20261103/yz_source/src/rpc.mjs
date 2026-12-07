import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {sourceLock} from './source-lock.mjs';
import { SUZController } from './controller.mjs';
import { persistSnapshot } from './snapshot-file.mjs';
// Isolated process only. Frozen v8 v2 protocol permits retaining a productive route.
process.env.HLD_PLANNER_PROTOCOL='2';
let controller=null, directory=null, eventIndex=0;
async function save() {
  try {
  const state=controller.snapshot();
  for(const e of state.events.slice(eventIndex)) fs.appendFileSync(path.join(directory,'mechanisms.jsonl'),JSON.stringify(e)+'\n');
  eventIndex=state.events.length;
  await persistSnapshot(directory,state);
  } catch(error) {error.fatal=true;throw error;}
}
const input=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
for await(const line of input) {
  let requestId=null;
  try {
    const request=JSON.parse(line);let result;
    requestId=request.request_id??null;
    if(request.op==='ping') {
      process.stdout.write(JSON.stringify({request_id:requestId,ok:true,result:{ready:true,protocol:2}})+'\n');
      continue;
    }
    if(request.op==='init') {
      if(controller)throw new Error('already initialized');
      directory=path.resolve(request.directory);fs.mkdirSync(directory,{recursive:true});
      if(fs.existsSync(path.join(directory,'controller.json')))throw new Error('existing run directory: use a fresh run; live resume requires explicit environment reconciliation');
      controller=new SUZController(request.config);
      if(request.capture_evolution_cuts===true&&controller.evolution) {
        const actualSource=sourceLock(path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..')).sha256;
        if(request.evolution_source_sha256&&request.evolution_source_sha256!==actualSource)throw Object.assign(new Error('evolution runtime source drift'),{fatal:true});
        let previous=null,serial=0;
        controller.evolutionCapture=({state,baseline_schedule})=>{
          try {
          // Avoid duplicate observation snapshots caused only by audit log growth.
          const key=createHash('sha256').update(JSON.stringify({...state,events:[],
            harnessEvolution:{...state.harnessEvolution,last_log_signature:null}})).digest('hex');
          if(key===previous)return;
          const cut={schema_version:1,kind:'schedule_cut',synthetic:false,
            runtime_source_sha256:actualSource,
            origin:'production_controller_before_policy_overlay',config:request.config,
            state,baseline_schedule,frame_directory:'../frames'};
          const dest=path.join(directory,'schedule-cuts');fs.mkdirSync(dest,{recursive:true});
          fs.writeFileSync(path.join(dest,`${String(++serial).padStart(6,'0')}-${key.slice(0,12)}.json`),JSON.stringify(cut),{flag:'wx'});
          previous=key;
          } catch(error) {error.fatal=true;throw error;}
        };
      }
      result={ready:true};
    } else {
      if(!controller)throw new Error('init required');
      if(controller.state.halted&&['observe','apply','propose'].includes(request.op))
        throw Object.assign(new Error('task already halted: '+controller.state.halted),{terminal:true});
      if(request.op==='observe') {
        result=controller.observe(request.value);
        fs.mkdirSync(path.join(directory,'frames'),{recursive:true});
        for(const [i,k] of (request.value.keyframes??[]).entries())
          fs.writeFileSync(path.join(directory,'frames',`T${controller.state.step}_${i}.png`),Buffer.from(k.base64,'base64'));
        fs.writeFileSync(path.join(directory,'frames',`${controller.state.current}.png`),Buffer.from(request.value.base64,'base64'));
      } else if(request.op==='context')result=controller.context(request.role,request.stage);
      else if(request.op==='apply')result=controller.apply(request.role,request.value,request.stage);
      else if(request.op==='error')result=controller.roleError(request.role,request.reason);
      else if(request.op==='propose')result=controller.propose(request.value);
      else if(request.op==='control')result=controller.control(request.value);
      else if(request.op==='schedule')result=controller.schedule();
      else if(request.op==='snapshot')result=controller.snapshot();
      else if(request.op==='halt')result=controller.halt(request.reason);
      else if(request.op==='reject_verification')result=controller.rejectVerification(request.reason);
      else if(request.op==='recover')result=controller.recover(request.kind,request.reason);
      else if(request.op==='release_critic')result=controller.releaseCritic(request.kind,request.reason);
      else if(request.op==='proposed_answer')result=controller.proposedAnswer(request.value);
      else if(request.op==='completion_candidate')result=controller.completionCandidate(request.value);
      else throw new Error('unknown operation');
    }
    if(!controller.adaptiveRecovery||!['context','snapshot','schedule'].includes(request.op))await save();
    process.stdout.write(JSON.stringify({request_id:requestId,ok:true,result:result??null})+'\n');
  } catch(error) {
    process.stdout.write(JSON.stringify({request_id:requestId,ok:false,error:error.message,error_code:error.code??null,fatal:error.fatal===true,terminal:error.terminal===true})+'\n');
    if(error.fatal) {input.close();process.exitCode=1;break;}
  }
}
