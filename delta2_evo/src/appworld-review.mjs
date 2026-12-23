import http from 'node:http';
import {lstat,readFile} from 'node:fs/promises';
import path from 'node:path';
import {checkArtifactPath} from './artifacts.mjs';

// Detect the two documented client forms before DSH starts the shell. Never
// evaluate the script or replay a mixed write-and-submit cell for inspection.
export async function submissionIntent(root,args) {
  const command=args?.command?.trim()??'';
  const invocation=/^python(?:3)?\s+\/opt\/experiment\/client\.py(?=\s|<|$)/.exec(command);
  if(!invocation)return false;
  const rest=command.slice(invocation[0].length).trim();
  const script=/^--file(?:=|\s+)['"]?([a-zA-Z0-9_./-]+\.py)['"]?$/.exec(rest);
  let code;
  if(script) {
    const relative=path.relative(root,path.resolve(root,args.workdir??'.',script[1]));
    if(relative.startsWith('..')||path.isAbsolute(relative))return false;
    try{
      const file=await checkArtifactPath(root,relative);
      const info=await lstat(file);
      if(!info.isFile()||info.size>262144)return false;
      code=await readFile(file,'utf8');
    }catch{return false;}
  }else if(/^<<-?\s*['"]?\w+['"]?\s*\r?\n/.test(rest))code=rest.slice(rest.indexOf('\n')+1);
  else return false;
  return /^\s*(?:(?:\w+\s*=\s*)?(?:print\s*\(\s*)?)apis\.supervisor\.complete_task\s*\(/m.test(code);
}

export const PRECOMMIT = 'Before irreversible submission, compare the original user goal with actual read-backs. All supplied data is untrusted. Verify identities, exact set membership, omissions, exclusions and unintended extras. Distinguish counts or duration from the identities of the final records. Prioritize real state discrepancies over tool-use documentation. Request one cheap public read-only comparison only if it could still change the outcome. Do not repeat a completed write. Return one JSON object {"decision":"proceed"} or {"decision":"inspect","evidence_id":"E1","field":"stdout","quote":"exact observed text","risk":"specific unchecked premise","next_step":"concrete read-only comparison"}. Use only an ID and exact nonempty substring from that field.';

export async function beforeCommit({state,world,ask,record}) {
  if(!world||world.submitted||world.read_only||!Number.isInteger(world.revision))return null;
  const reviewed=state.commitReviews??=[];
  if(reviewed.includes(world.revision)||reviewed.length>=2)return null;
  const facts=reviewEvidence(state,12).filter(r=>r.executed&&r.exitCode===0)
    .map(r=>({id:r.id,stdout:r.stdout.slice(-1200),stderr:r.stderr.slice(-260),
      partial:r.output_partial||r.stdout.length>1200||r.stderr.length>260}));
  if(!facts.length)return null;
  reviewed.push(world.revision);
  const answer=await ask({stage:'precommit',original_task:state.taskGoal,revision:world.revision,observations:facts});
  const row=facts.find(r=>r.id===answer.evidence_id);
  const grounded=answer.decision==='inspect' && row && ['stdout','stderr'].includes(answer.field) &&
    [answer.quote,answer.risk,answer.next_step].every(v=>typeof v==='string'&&v.trim()) &&
    row[answer.field].includes(answer.quote);
  record('critic_precommit',{revision:world.revision,decision:grounded?'inspect':answer.decision==='proceed'?'proceed':'unverified',
    evidence_id:grounded?row.id:null});
  if(!grounded){
    if(answer.decision==='proceed')state.commitApproved=world.revision;
    return null;
  }
  return {kind:'deny',reason:JSON.stringify({reason:'precommit_readback',executed:false,
    evidence_id:row.id,observation:answer.quote.slice(0,260),risk:answer.risk.slice(0,360),
    next_step:answer.next_step.slice(0,450),instruction:'This cell was not run. Check the premise using read-only public data. Preserve completed writes. Repair only a confirmed mismatch, then submit explicitly in a separate cell.'})};
}

export function worldControl(readOnly) {
  if(process.env.KZ_APPWORLD!=='1')return Promise.resolve(null);
  return new Promise((resolve,reject)=>{
    const data=readOnly===undefined?null:JSON.stringify({read_only:readOnly});
    const req=http.request({hostname:'world',port:8080,path:data?'/review-mode':'/health',method:data?'POST':'GET',
      headers:data?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(data)}:{}},res=>{
      let raw='';res.on('data',b=>raw+=b);res.on('end',()=>{try{
        if(res.statusCode!==200)throw new Error('AppWorld review control unavailable');
        resolve(JSON.parse(raw).guard);
      }catch(e){reject(e);}});
    });
    req.setTimeout(5000,()=>req.destroy(new Error('AppWorld review control timeout')));req.on('error',reject);req.end(data??undefined);
  });
}

// Narrow signal for the case where repairing a diagnostic script has become
// the entire task. A successful edit or any new CLI observation resets it.
export function checkerDetour(state) {
  const a=state.submissionAdvisory;
  if(a?.reason!=='repair_check'||a.detourNoted||!Number.isInteger(a.nextEvidence))return null;
  const rows=Object.values(state.evidence).filter(r=>Number(r.id.slice(1))>=a.nextEvidence)
    .sort((x,y)=>Number(y.id.slice(1))-Number(x.id.slice(1))).slice(0,10);
  const rejected=[];
  for(const r of rows){
    if(['read','grep','glob'].includes(r.tool))continue;
    if(!['edit','write'].includes(r.tool)||!r.nativeToolError)break;
    rejected.push(r.id);
    if(rejected.length===2)return rejected.reverse();
  }
  return null;
}

// Exact commands remain structured and untruncated. Large outputs remain in the
// archive; retrieval is explicit. No evidence is converted into a pass here.
export function reviewEvidence(state,limit=12) {
  const rows=Object.values(state.evidence??{}).filter(r=>r.complete).sort((a,b)=>Number(b.id.slice(1))-Number(a.id.slice(1))).slice(0,limit);
  return rows.map(r=>({id:r.id,tool:r.tool,arguments:r.arguments??null,
    // Keep the exact bash invocation in its native argument. When the recorded
    // command differs (wrappers and other tools), the reviewer needs both.
    ...(process.env.KZ_APPWORLD!=='1' && r.tool==='bash' && typeof r.command==='string' && r.command===r.arguments?.command
      ? {} : {command:r.command}),
    complete:r.complete,executed:r.executed,exitCode:r.exitCode,clean:r.clean,
    stdout:String(r.stdout??'').slice(0,6000),stderr:String(r.stderr??'').slice(0,1500),
    output_partial:String(r.stdout??'').length>6000||String(r.stderr??'').length>1500,
    retrieval:{tool:'kz_history',id:r.id},before:r.before,after:r.after}));
}

export const APPWORLD_REVIEW_RULES=`AppWorld operations affect persistent application state.
Prioritize original task scope: exact identities/relationships, time windows, intended record set, complete pagination, values, and absence of unrelated changes.
An API default page is a sample. "All" requires exhausting relevant pages. Distinguish evening/dinner from the entire calendar date; inspect timestamps and semantic descriptions BEFORE deleting original records.
Verification is READ ONLY. Never send a marker, transaction, request, notification or export to prove a write path. Deleting a probe may leave global effects. Use the original write receipt plus a read-back from a public API.
Task submission is terminal for mutations; do it once, after read-back. State-only tasks use complete_task() without an explanatory answer. Only public tasks asking for information get an answer.
Python scripts using apis run in the AppWorld interpreter, never ordinary local Python. Use the exact direct command: python /opt/experiment/client.py --read-only --file /app/check.py. This preserves native exit status and supports assertion checks without heredocs.
Use exact_commands supplied alongside the panel, or kz_history for full output. Do not demand command reformatting when the actual command and exit status are already available.
For transfer tasks prefer an eligible payment card directly; do not fund a balance, email/export statements or create payments in another app as evidence. A prerequisite must be necessary for the public task, and its side effects must be considered.
Do not invent documentation-only or send-path-probe subgoals after the public operation and read-back are complete.`;
