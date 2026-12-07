import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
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
      controller=new SUZController(request.config);result={ready:true};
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
      else if(request.op==='stage_contract')result=controller.stageContract(request.value);
      else if(request.op==='apply')result=controller.apply(request.role,request.value,request.stage);
      else if(request.op==='error')result=controller.roleError(request.role,request.reason);
      else if(request.op==='propose')result=controller.propose(request.value);
      else if(request.op==='control')result=controller.control(request.value);
      else if(request.op==='schedule')result=controller.schedule();
      else if(request.op==='workflow_start')result=controller.workflowStart(request.value);
      else if(request.op==='workflow_next')result=controller.workflowNext(request.value);
      else if(request.op==='workflow_record')result=controller.workflowRecord(request.value);
      else if(request.op==='main_start')result=controller.mainStart(request.value);
      else if(request.op==='main_next')result=controller.mainNext(request.value);
      else if(request.op==='main_record')result=controller.mainRecord(request.value);
      else if(request.op==='snapshot')result=controller.snapshot();
      else if(request.op==='halt')result=controller.halt(request.reason);
      else if(request.op==='reject_verification')result=controller.rejectVerification(request.reason);
      else if(request.op==='recover')result=controller.recover(request.kind,request.reason);
      else if(request.op==='release_critic')result=controller.releaseCritic(request.kind,request.reason);
      else if(request.op==='proposed_answer')result=controller.proposedAnswer(request.value);
      else if(request.op==='failure_review')result=controller.failureReview(request.value);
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
