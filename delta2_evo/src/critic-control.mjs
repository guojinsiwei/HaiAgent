import {CompletedFormatError} from './roles.mjs';
import {digest} from './policy.mjs';

// A single extra role call may repair a *completed* malformed verdict. The
// immutable plan and observations stay local. The callback cannot execute tools.
export async function readVerdict({request,decode,spare,signal,record}) {
  for(let n=0;n<2;n++) {
    signal?.throwIfAborted();
    let completed=false;
    try {
      const response=await request(n);
      completed=true;
      const v=decode(response);
      if(!['accept','revise'].includes(v?.decision)||!Array.isArray(v.gaps)||
         !Array.isArray(v.checks)||v.checks.length||!Array.isArray(v.requirements))
        throw Error('invalid critic verdict');
      return v;
    } catch(err) {
      if(n||signal?.aborted||(!completed && !(err instanceof CompletedFormatError))||!spare())throw err;
      record('critic_verdict_repair',{reason:completed?'schema':'json',repeat_tools:false});
    }
  }
}

// Restrict setup failures to a single-frame import error in the reviewer's
// inline probe. An error coming from project code remains observable.
export function probeSetupError(r,publicTask) {
  if(r.command_execution!=='failed'||!r.execution_identity?.exact_command||!r.observation_complete)return null;
  const text=String(r.stderr??'').trim();
  if(/_editable_loader\.py[^\n]*in (?:_?rebuild|find_spec)\b/u.test(text) &&
     /(?:PermissionError:|Read-only file system|ninja: error:.*Permission denied)/i.test(text))
    return 'The editable loader requires a writable rebuild. Keep the reviewer read-only. Use a different public check without changing the loader, or ask Solver to run the normal build and targeted test.';
  if(!/^\s*(?:env\s+(?:\w+=\S+\s+)*)?python(?:3(?:\.\d+)?)?\s+(?:-B\s+)?-c\s/.test(r.command.command))return null;
  const mismatch=/^Traceback \(most recent call last\):\r?\n\s+File "<string>", line \d+, in <module>\r?\nImportError: cannot import name ['"]([\w]+)['"] from ['"]([\w.]+)['"][^\r\n]*$/u.exec(text);
  if(!mismatch||publicTask.includes(mismatch[1]))return null;
  return 'Inline checker imported an unverified symbol. Use an observed public entry point: '+mismatch[2]+'.'+mismatch[1];
}

// One route reconsideration per concrete public contradiction. The planner
// selects the next route; an ordinary execution error alone cannot trigger it.
export function reviewRoute(planner,state,concern,receipt) {
  if(!planner.enabled||!planner.active()||!concern||!receipt?.check_available||
     !receipt.observation_complete||!receipt.execution_identity?.exact_command||
     receipt.evidence_id!==concern.evidence_id||!state.evidence?.[concern.evidence_id])return false;
  const key=digest([concern.requirement_ref,concern.observation,receipt.command.command]);
  const seen=state.reviewedContradictions??=[];
  if(seen.includes(key))return false;
  // A failed probe can reveal a local defect on an otherwise good route.
  // Keep route_window's option to retain it. Never replace a stronger trigger.
  if(planner.state.pending?.delta2Followup)return false;
  planner.queue('route_window',[concern.evidence_id]);
  const pending=planner.state.pending;
  if(pending?.kind!=='route_window'||!pending.evidence_ids.includes(concern.evidence_id))return false;
  seen.push(key);
  pending.counterexample={...concern,command:receipt.command.command.slice(0,420)};
  return true;
}
