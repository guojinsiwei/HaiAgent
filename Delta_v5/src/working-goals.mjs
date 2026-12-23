import {posix} from 'node:path';
import {createHash} from 'node:crypto';
import {readTaskInstruction} from './task-instruction.mjs';
import {reviewInstructionLines} from './public-contract.mjs';
import {relativeTarget} from './memory.mjs';
import {clip} from './terminal.mjs';

// Model-generated checks are proposals. Only observed execution can pass a goal.
export const PLAN_GOALS = 'Include "working_goals":[{"title":"observable result","acceptance":"one public behavior","targets":["relative/path"],"depends_on":[],"verification":{"arguments":{"command":"existing direct public test","description":"behavior"},"stdout_contains":["observable marker"]}}]. Give 1-5 goals G1 onward, including actual implementation, compatibility and delivery where required. Use the affected source or deliverable as target. Prefer actual direct executable checks to plans. If unknown omit verification and fill it on discovery. Only depend on earlier IDs when necessary. Never use a shell pipeline as proof.';

export const UPDATE_GOALS = 'For observed public checks covering a pending working goal include top-level goal_bindings:[{subgoal_id:"G1",revision:1,evidence_id:"E12",reason:"what this exact check demonstrates",stdout_contains:["observed marker"]}]. Use actual current receipts, not tool intentions. For untested goals supply goal_checks:[{id:"G1",revision:1,targets:["source file"],verification:{arguments:{command:"direct public test"},stdout_contains:["expected marker"]},reason:"why this is the right test"}] as needed. Keep stable IDs and criteria. No new call is needed for these fields.';

export const CHECK_GOALS = 'For plan_checks attach goal_ids like ["G1"] to each check that directly exercises those working goals. Use IDs from working_goals. Do not equate broad symptoms or file presence with correctness. Preserve settled criteria. Exercise the highest-risk distinction through a public interface. Replace unavailable diagnostics with a feasible alternative. Missing implementation requires repair_implementation even when a platform-specific check is unavailable. Preserve unresolved differences between competing input sources, direct and indirect invocation, filtering and compatibility. A modified mock or a case with identical inputs cannot distinguish alternatives.';

export function proposedGoals(value) {
  if(!Array.isArray(value))return [];
  return value.filter(g=>typeof g?.title==='string'&&g.title.trim()&&typeof g.acceptance==='string'&&g.acceptance.trim())
    .slice(0,6).map((g,i)=>{
      const v=g.verification, args=v?.arguments;
      const depends=Array.isArray(g.depends_on)?g.depends_on.filter(id=>typeof id==='string'&&/^G[1-9]$/.test(id)&&Number(id.slice(1))<=i):[];
      const goal={id:'G'+(i+1),title:clip(g.title,120),acceptance:clip(g.acceptance,420),depends_on:[...new Set(depends)],
        targets:Array.isArray(g.targets)?g.targets.filter(t=>typeof t==='string').slice(0,6):[]};
      if(typeof args?.command==='string' && args.command.length<=600 && Array.isArray(v.stdout_contains))
        goal.verification={arguments:{command:args.command,description:clip(String(args.description??g.title),170)},
          stdout_contains:v.stdout_contains.slice(0,5),...(v.exit_code===0?{exit_code:0}:{})};
      return goal;
    });
}

// Only follow an explicit public task reference once. No recursive includes.
export async function publicBrief(root,task) {
  const ref=task.match(/\b(?:open|read|follow|consult)\b[^\n.!?]{0,90}?\b(?:at|in|from)\s+[\x60"']?((?:[\w-]+\/)*[\w-]+\.(?:md|txt|rst))(?=[\s\x60"'.;,]|$)/iu);
  if(!ref)return null;
  const dir=task.match(/\b(?:in|under|inside)\s+(?:the\s+)?(?:folder|directory)\s+[\x60"']?([\w/-]+)(?=[\s\x60"'.;,]|$)/iu)?.[1]??'';
  if(dir.startsWith('/')||dir.includes('..'))return null;
  return extractBrief(await readTaskInstruction(root,ref[1],65536),dir);
}

export function extractBrief(doc,dir='') {
  const lines=reviewInstructionLines(doc.text).filter(line=>!line.includes('\n')).map(l=>l.replace(/\s+/gu,' ').trim());
  const questions=lines.filter(l=>/^(?:why|which|what|how|explain|describe|for each|for every|identify)\b/i.test(l)&&
    (/\?|\b(?:explain|describe|identify)\b/i.test(l))&&!/\b(?:example|optional)\b/i.test(l));
  const files=new Map();
  for(const line of lines){
    if(!/\b(?:create|produce|submit|save|write|record|deliver|turn in)\b/i.test(line)||
       /\b(?:do not|never|avoid|optional|example|instead of|must not|not required)\b/i.test(line))continue;
    const conditional=/^if\b/i.test(line);
    if(conditional&&(!/\bquestions\b/i.test(line)||!questions.length))continue;
    for(const m of line.matchAll(/(?<![.\w/-])((?:[\w-]+\/)*[\w-]+[*.\w-]*\.(?:txt|md|json|csv|tsv|pdf|html|yaml|yml))(?=[\s\x60'",;:.]|$)/giu)){
      let name=m[1];
      if(/\b(?:from|using|read|input|load)\s+[\x60"']?$/i.test(line.slice(0,m.index)))continue;
      if(name.includes('*')){
        if(!dir||!conditional||!name.match(/^[\w-]+\*\.\w+$/))continue;
        name=name.replace('*',posix.basename(dir));
      }
      if(dir&&!name.startsWith(dir+'/'))name=posix.join(dir,name);
      try{name=relativeTarget(name);}catch{continue;}
      if(/(?:^|\/)(?:tests?|secrets?|grader|verifier|solutions?|credentials?)(?:\/|$)/i.test(name))continue;
      if(files.has(name)||files.size>=12)continue;
      files.set(name,{path:name,requirement:clip(line,350),
        ...(conditional?{conditional:true,questions:questions.slice(0,3).map(x=>clip(x,210))}:{}),
        ...(/\b(?:hours?|minutes?)\b.*\bspent\b/i.test(line)?{duration:true}:{})});
    }
  }
  return {path:doc.path,sha256:doc.sha256,dir,files:[...files.values()]};
}

export const briefPaths = s=>s.publicBrief?.files.map(x=>x.path)??[];

// A passing edited test may have stopped exercising the original interface.
// Retain fingerprints and original line numbers only. New cases do not count
// as changes to the old checks, and restoring an assertion clears the warning.
async function checkLines(root,path){
  const doc=await readTaskInstruction(root,path,1024*1024);
  const lines=[];
  for(const [i,raw] of doc.text.split('\n').entries()){
    const line=raw.trim();
    if(/^(?:#|\/\/)/.test(line)||!/\b(?:assert\w*|expect|mock\w*|patch\w*|monkeypatch|spyOn|raises|should|verify)\b/i.test(line))continue;
    lines.push([i+1,createHash('sha256').update(line).digest('hex').slice(0,24)]);
  }
  return lines;
}
export async function rememberPublicTests(state,root,paths){
  for(const path of paths){
    if(!/(?:^|\/)(?:tests?|specs?)\/|(?:^|\/)(?:test_|spec_).*\.|[._](?:spec|test)\./i.test(path))continue;
    const saved=state.originalChecks??={};
    if(Object.hasOwn(saved,path)||Object.keys(saved).length>=8)continue;
    try{saved[path]=(await checkLines(root,path)).slice(0,256);}
    catch(error){if(error.code==='TASK_INSTRUCTION_MISSING')saved[path]=[];}
  }
}
export async function changedChecks(state,root){
  const changed=[];
  for(const [path,lines] of Object.entries(state.originalChecks??{})){
    if(!lines.length)continue;
    const counts=new Map();
    try{
      for(const [,key] of await checkLines(root,path))counts.set(key,(counts.get(key)??0)+1);
    }catch(error){
      if(!['TASK_INSTRUCTION_MISSING','TASK_INSTRUCTION_EMPTY'].includes(error.code)){
        changed.push({path,unverified:true});continue;
      }
    }
    const lost=[];
    for(const [line,key] of lines){
      if(counts.get(key))counts.set(key,counts.get(key)-1);
      else lost.push(line);
    }
    if(lost.length)changed.push({path,original_lines:lost.slice(0,8),count:lost.length});
  }
  return changed;
}

export function deliveryFocus(s, now=Date.now()) {
  const items=s.publicBrief?.files.filter(x=>s.delivery?.missing?.includes(x.path))??[];
  if(!items.length)return null;
  const elapsed=Math.max(0,Math.floor((now-s.startedAt)/1000));
  return {source:s.publicBrief.path,items,
    ...(items.some(x=>x.duration)&&Number.isFinite(elapsed)?
      {session_elapsed_seconds:elapsed,timing:'Use observed task time in the requested units. Round as required. Never guess another person’s time.'}:{}),
    action:'Complete the outstanding outputs in the target directory. Verify content and paths. Resolve conditional items from the handout. Empty placeholders do not count.'};
}

export function reviewGoals(goals) {
  return Object.entries(goals.state.items).slice(0,12).map(([id,x])=>({
    id,status:x.status,revision:x.revision,targets:x.definition.targets,acceptance:clip(x.definition.acceptance,420),
    public_check:x.definition.verification?.arguments?.command,
    latest_outcome:x.lastEvidence??null,current_receipt:x.proof?.evidence??null
  }));
}

export function repairFocus(reason,detail,ledger,goals,delivery) {
  const gap=ledger.open().find(g=>g.status!=='closed'&&g.next_step);
  const pending=reviewGoals(goals).find(x=>x.status==='needs_work'||x.status==='needs_recheck');
  if(reason==='checker_unavailable'){
    const last=Array.isArray(detail)?detail[0]:detail;
    return {reason,obligation:gap?.id,failed_check:clip(String(last?.command?.command??''),210),
      next:clip(String(last?.error||last?.diagnostic?.at(-1)||'The checker did not run on a verified workspace.'),340),
      action:'Change the verification method. Use a direct portable check with distinct inputs, an existing fixture, or a read-only query. Build in writable scratch when necessary. Do not repeat the unavailable check until its precondition changes.'};
  }
  if(!gap&&!pending&&!detail?.next_step&&!delivery)return null;
  return {reason,delivery,goal:pending,obligation:gap?.id,
    next:clip(String(detail?.next_step||gap?.next_step||pending?.public_check||delivery?.action||pending?.acceptance),460),
    action:reason==='repair_implementation'?'Act on the missing implementation now, then run the relevant public check.':
      'Resolve this specific gap with the smallest independent check or repair. Reuse unchanged observations. Identify the precise blocker if action is unavailable.'};
}
