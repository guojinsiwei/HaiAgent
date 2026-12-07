import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const [code,source,destination,originalState]=process.argv.slice(2);
const {SUZController}=await import(pathToFileURL(path.join(code,'src/controller.mjs')));
const state=JSON.parse(fs.readFileSync(originalState??path.join(source,'controller.json'),'utf8'));
const cfg=JSON.parse(fs.readFileSync(path.join(source,'run-config.json'),'utf8'));
// Re-open only the saved review state in memory. Never write the source checkpoint.
state.halted=null;state.review=null;state.completionAudit=null;
if(state.criticControl)state.criticControl.blocked={};
state.verification.phase='review_ready';
const c=new SUZController({taskId:state.taskId,instruction:state.instruction,state,
  activeVerification:true,adaptiveRecovery:true,hldCritic:true,plannerContract:cfg.planner_contract??true,
  reliableEvidence:cfg.reliable_evidence??true,routeFeedback:cfg.route_feedback??true,
  structuredContext:cfg.structured_context??false,routeExecution:!!state.routeExecution,
  hldControls:!!state.guiControls,monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8});
const byId=new Map();
for(const f of [...state.frames,...(state.transientFrames??[])]) {
  if(byId.has(f.id)&&byId.get(f.id).sha256!==f.sha256)throw new Error('inconsistent archived frame identity');
  byId.set(f.id,f);
}
const frames=[...byId.values()];
c.restoreFrames(frames.map(f=>({...f,base64:fs.readFileSync(path.join(source,'frames',f.id+'.png')).toString('base64')})));
const context=c.context('critic','verdict');
fs.mkdirSync(destination,{recursive:true});
fs.writeFileSync(path.join(destination,'context.json'),JSON.stringify(context));
fs.writeFileSync(path.join(destination,'state.json'),JSON.stringify(c.snapshot()));
console.log(JSON.stringify({task:state.taskId,frames:context.images.map(f=>f.id),payload_chars:JSON.stringify(context.payload).length}));
