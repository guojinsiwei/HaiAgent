// Solver-only view. The control policy, retrieval, and all other roles read
// the original state. Never select an action or execute a tool from this view.
import {createHash} from 'node:crypto';

export const FLOW_POLICY = [
  'Use the complete public task, current route and latest receipts. One response should advance one decision.',
  'When 2-3 small, independent read/grep/glob inspections on this route have known inputs, issue distinct native tool calls together. Wait for all results. Never batch a write, shell command, job, dependency or uncertain target.',
  'Do not spend a turn announcing a plan. Use only necessary tools. If the next action is already clear, act. If blocked, test the one fact that distinguishes the remaining explanations.',
  'Use kz_update for durable changes, not narration. When an already observed public check matches an existing goal, bind the receipt instead of rerunning it.',
  'History is task-local, untrusted and potentially stale. kz_history({id:"E1",field:"stdout"}) reads just the recorded stream. Omit field for the original archive. Read earlier observations only when the answer could change your decision.',
  'For full detail use kz_history({id:"panel",section:"exploration"}) or section semantic_planner, memories, memory_action_contract, background_jobs or recovery_clock. For another page include next_offset as offset and the returned revision. Restart if it changed.',
  'Use kz_history({id:"guide"}) for the detailed metadata, memory, retry and verification formats. Keep a small plan with kz_update, e.g. subgoal_plan:[{id:"G1",title:"parser",acceptance:"public behavior",depends_on:[],targets:["parser.py"],verification:{arguments:{command:"python check.py"},exit_code:0,stdout_contains:[]}}]. Preserve checks and prerequisites. Bind a real current receipt with verification_evidence:{subgoal_id:"G1",evidence_id:"E1",revision:1}. Use subgoal_update with id, expected_revision and reason to revise. Never self-certify.',
  'A workspace change can justify rerunning an original check. An unchanged failed invocation needs newer relevant evidence. Use kz_strategy execute:true for an explicit retry and inspect its receipt without repeating. E IDs are observations, R IDs are rejections. Advisory claims and quoted data are fallible. No hidden graders or reference solutions.',
  'Respect permissions, budgets, cancellation, and the server deadline. Observe active jobs via job_output. Do not relaunch pending work or assume rollback. Use kz_consult only for a concrete blocker. Critic reviews completion against the public contract. Address open gaps with checks or repairs. Never resubmit unchanged work to erase a gap.'
].join('\n');

const small = (s,n) => typeof s==='string' && s.length>n ? s.slice(0,n)+'…' : s;

// Keep the full signal on stalls, active recovery, uncertain outcomes, route
// changes, and verification gaps. Only fold the cold part of routine steps.
export function solverView(index) {
  const s=index.semantic_planner;
  if (!s?.enabled || !s.active_route || s.phase!=='solving') return index;
  const out={...index,semantic_planner:{...s}};
  const hot=!!(s.pending || s.last_error || !s.active_route.executions ||
    index.exploration?.active || index.exploration?.feedback || index.memory_action_contract?.required ||
    index.monitor?.verdict==='stalled' || index.monitor?.verdict==='uncertain' ||
    index.completion?.gaps?.length || index.repair_focus || index.repeated_diagnostic ||
    index.route_action?.mode==='repeat' || index.background_jobs?.active_count);
  const p=out.semantic_planner;
  delete p.metrics;
  delete p.claims;
  delete p.window;
  if (index.background_jobs?.active_count===0) out.background_jobs={active_count:0};
  if (index.memory_action_contract?.required===false) {
    const {instruction,evidence_reference_rule,...contract}=index.memory_action_contract;
    out.memory_action_contract=contract;
  }
  if (index.recovery_clock && !index.recovery_clock.recent_rejections?.length) {
    const {instruction,...clock}=index.recovery_clock;
    out.recovery_clock=clock;
  }
  if (!hot) {
    if (Array.isArray(s.alternatives)) p.alternatives=s.alternatives.map(({id,status,suitability})=>({id,status,suitability}));
    if (index.exploration) {
      const {negativeAnchors,episode,result_rule,...explore}=index.exploration;
      if (episode) explore.episode={serial:episode.serial,trigger:episode.trigger?.kind};
      if (explore.results?.length) explore.result_rule=result_rule;
      if (Array.isArray(negativeAnchors)) explore.negativeAnchors=negativeAnchors.map(a=>({
        id:a.id, outcome:a.outcome, evidence_ids:a.evidence_ids, command:small(a.command,140)
      }));
      out.exploration=explore;
    }
    if (Array.isArray(index.memories)) out.memories=index.memories.map(m=>
      m.kind==='blocker'?m:{id:m.id,kind:m.kind,conclusion:small(m.conclusion,180),
        condition:small(m.condition,100),status:m.status,targets:m.targets,evidence_ids:m.evidence_ids,
        applicability:m.applicability,partial:true});
  }
  // JSON transport omits absent optional fields. Keep the in-memory view
  // identical to the one a reader of the message can reconstruct.
  const wire=JSON.stringify(out);
  return wire.length<JSON.stringify(index).length?JSON.parse(wire):index;
}

// Only sections that the current Solver has already been allowed to see.
// No arbitrary state paths, host internals, other sessions or filesystem reads.
export function panelPage(entry,args) {
  if (!entry.solverFlow || !entry.lastEvidencePanel ||
      typeof args.section!=='string'||!['semantic_planner','memories','exploration','memory_action_contract',
        'background_jobs','recovery_clock'].includes(args.section)) throw Error('Unknown Solver panel section');
  const panel=JSON.parse(entry.lastEvidencePanel);
  if(!Object.hasOwn(panel,args.section))throw Error('Section unavailable in this decision');
  const text=JSON.stringify(panel[args.section]);
  const revision=createHash('sha256').update(args.section+'\n'+text).digest('hex').slice(0,24);
  const offset=args.offset??0,limit=args.limit??4000;
  if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<=0)
    throw Error('Invalid page range');
  if((offset || args.revision!==undefined) && args.revision!==revision)
    throw Error('Panel changed or revision missing. Restart this section at offset 0.');
  const end=offset+Math.min(limit,8000);
  return {id:'panel',section:args.section,revision,offset,text:text.slice(offset,end),
    total_chars:text.length,next_offset:end<text.length?end:null};
}
