import { actionKey } from './policy.mjs';

// Only compare the names of scratch products written by the command itself.
// Numeric input names, program text, flags, constant data and aliasing matter.
// This projection is used for feedback only, never as a cache or executable.
function scratchKey(call) {
  const args=call.arguments, command=args?.command;
  if(call.name!=='bash'||args.run_in_background||typeof command!=='string')return null;
  const outputs=new Set();
  for(const m of command.matchAll(/(?:^|\s)(?:>|-o)\s*["']?(\/(?:var\/)?tmp\/[\w./-]+)/gu))outputs.add(m[1]);
  if(!outputs.size)return null;
  const serials=new Map();
  const normalized=command.replace(/\/(?:var\/)?tmp\/[\w./-]+/gu,path=>{
    if(!outputs.has(path))return path;
    const parts=path.match(/^(.*?)(\d+)((?:\.[A-Za-z_][\w.-]*)?)$/u);
    if(!parts)return path;
    const id=parts[1]+'#'+parts[2];
    if(!serials.has(id))serials.set(id,serials.size);
    return parts[1]+'{scratch:'+serials.get(id)+'}'+parts[3];
  });
  return serials.size?actionKey({...call,arguments:{...args,command:normalized}}):null;
}

export function observeScratch(task,call,row) {
  if(!row.complete||!row.executed||row.nativeToolError||row.jobStage||!Number.isInteger(row.exitCode)||/^kz-(?:critic|rollback)-/u.test(call.callId))return;
  const key=scratchKey(call);
  if(!key)return;
  const state=task.state, prior=state.scratchProbe;
  const same=prior?.key===key && state.observed-prior.step<=6 && row.exitCode===prior.exit &&
    prior.stdout===row.rawHashes.stdout && prior.stderr===row.rawHashes.stderr &&
    (!row.before?.startsWith('sha256:')||row.before===row.after) &&
    (!prior.scope?.startsWith('sha256:')||row.before===prior.scope);
  const ids=[...(same?prior.ids:[]),row.id].slice(-3);
  const count=same?prior.count+1:1;
  state.scratchProbe={key,step:state.observed,scope:row.after,count,ids,exit:row.exitCode,
    stdout:row.rawHashes.stdout,stderr:row.rawHashes.stderr,route:row.semanticRoute??null};
  if(count>=3) {
    row.repeatedScratchProbe={count,receipts:ids};
    if(count===3)task.planner.queue('repeated_observation_loop',ids);
  }
}

export function scratchFollowup(task,call,scope) {
  const state=task.state, probe=state.scratchProbe;
  if(!probe||probe.count<3||state.observed-probe.step>6||probe.key!==scratchKey(call)||
      probe.scope?.startsWith('sha256:')&&probe.scope!==scope)return null;
  const active=task.planner.active(), route=active?.id??null;
  const previous=state.scratchPrompt;
  if(previous?.key===probe.key && (previous.last===probe.ids.at(-1) ||
      previous.route===route && probe.count>=previous.count && probe.count-previous.count<8))return null;
  state.scratchPrompt={key:probe.key,count:probe.count,route,last:probe.ids.at(-1)};
  return {allowed:false,executed:false,reason:'repeated_scratch_probe',receipts:probe.ids,
    equal_results:probe.count,previous_route:probe.route,active_route:route,
    next_planned_step:active?.steps?.[0]?.slice(0,220),progress_signal:active?.progress_signal?.slice(0,220),
    instruction:'The prior runs produced identical exit status and streams with the same code and inputs apart from scratch output names. Test the target or prediction of the active route directly. If an intentional fresh measurement is needed, submit it again to execute.'};
}
