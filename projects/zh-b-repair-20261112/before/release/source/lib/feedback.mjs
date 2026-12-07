import {createHash} from 'node:crypto';
import {validateHarnessConfig} from '../yz_source/src/harness-policy.mjs';

export const sha256=bytes=>createHash('sha256').update(bytes).digest('hex');
// Only aggregated policy signals cross the task boundary. Original snapshots
// remain separate evidence; memory text, task answers and local IDs do not move.
export function summarizeSnapshot(bytes,provenance='synthetic') {
  if(!['production_snapshot','synthetic'].includes(provenance))throw Error('invalid provenance');
  const state=JSON.parse(bytes.toString());
  const config=validateHarnessConfig(state.harnessEvolution);
  if(!config||typeof state.taskId!=='string'||!state.taskId.trim()||!Array.isArray(state.events))
    throw Error('snapshot requires a pinned harness policy and task identity');
  const failures=new Set(),pressure=new Set();
  for(let i=0;i<state.events.length;i++) {
    const event=state.events[i];
    if(event.type==='harness_evolution_feedback') {
      const row=state.evidence?.[event.evidence_id];
      const accepted=state.events.slice(0,i).findLast(e=>e.type==='role_applied'&&e.role==='monitor');
      if(event.policy_id!==config.policy_id||accepted?.step!==event.step||!row?.executed||!row.complete||
         !['success','unknown'].includes(row.receipt_status)||!['effective','ineffective'].includes(event.outcome)||
         typeof event.memory_failure!=='boolean'||(event.memory_failure&&event.outcome!=='ineffective'))
        throw Error('invalid accepted feedback provenance');
      if(event.memory_failure===true)failures.add(event.evidence_id);
    }
    if(event.type==='structured_context_supplied'&&event.role==='solver') {
      const m=event.management;
      if(m?.soft_overflow===true||Object.entries(m?.omitted??{}).some(([k,n])=>
        ['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'].includes(k)&&n>0))
        pressure.add(`${event.step}:${event.frame_id}`);
    }
  }
  return {schema_version:1,task_id:state.taskId,snapshot_sha256:sha256(bytes),policy_id:config.policy_id,
    signals:{memory_failures:failures.size,history_pressure:pressure.size},provenance};
}
