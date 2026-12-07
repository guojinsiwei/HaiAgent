// Distinct frozen local prefixes establish evidence coverage. The fraction of
// changed prefixes is diagnostic; quality is decided by paid and task gates.
import {createHash} from 'node:crypto';
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const digest=x=>createHash('sha256').update(JSON.stringify(stable(x))).digest('hex');
export const BEHAVIOR_COVERAGE_REQUIREMENTS=Object.freeze({min_distinct_cases:2});
const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
export const isMainVersion=v=>v?.workflow?.hook==='agent_main';

export function assessBehaviorCoverage({baseline,candidate,cases,runtime_sha256}) {
  const applicable=isMainVersion(baseline)||isMainVersion(candidate);
  const report={schema_version:1,producer:'native_main_workflow_behavior_coverage',applicable,
    parent_id:baseline.id,candidate_id:candidate.id,parent_graph_sha256:digest(baseline.workflow??null),
    candidate_graph_sha256:digest(candidate.workflow??null),runtime_sha256,requirements:{...BEHAVIOR_COVERAGE_REQUIREMENTS},
    distinct_cases:0,changed_cases:0,change_ratio:0,eligible:true,reasons:[]};
  if(!applicable)return report;
  const identities=new Set(),sourceIdentities=new Set(),kinds=new Set();
  for(const row of cases??[]) {
    if(!sha(row.frozen_input_sha256)||typeof row.source_identity!=='string'||!row.source_identity||!['normal','failure'].includes(row.kind)||
      !Array.isArray(row.baseline_operations)||!Array.isArray(row.candidate_operations)) {
      report.reasons.push('unverifiable_behavior_case');continue;
    }
    if(identities.has(row.frozen_input_sha256)||sourceIdentities.has(row.source_identity)) {report.reasons.push('duplicate_frozen_behavior_input');continue;}
    identities.add(row.frozen_input_sha256);sourceIdentities.add(row.source_identity);kinds.add(row.kind);report.distinct_cases++;
    if(digest(row.baseline_operations)!==digest(row.candidate_operations))report.changed_cases++;
  }
  report.change_ratio=report.distinct_cases?report.changed_cases/report.distinct_cases:0;
  if(report.distinct_cases<BEHAVIOR_COVERAGE_REQUIREMENTS.min_distinct_cases)report.reasons.push('insufficient_distinct_behavior_cases');
  if(!kinds.has('normal')||!kinds.has('failure'))report.reasons.push('normal_and_failure_behavior_cases_required');
  report.eligible=report.reasons.length===0;return report;
}
