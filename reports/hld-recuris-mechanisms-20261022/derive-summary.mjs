import fs from 'node:fs';
import assert from 'node:assert/strict';
const path=new URL('./audit-results.json',import.meta.url);
const data=JSON.parse(fs.readFileSync(path,'utf8').replace(/^\uFEFF/,''));
assert.equal(data.records.length,612);
assert.equal(data.records.filter(r=>!r.log_files.length).length,0);
for(const [key,a] of Object.entries(data.aggregates)) {
  const rs=data.records.filter(r=>`${r.group}/${r.arm}`===key);
  const accepted=rs.filter(r=>['accept','accepted','public_review_accepted'].includes(r.final?.critic_decision));
  a.runs_critic_accept=accepted.length;
  a.accepted_official_pass=accepted.filter(r=>r.score===1).length;
}
const reports={};
for(const [name,groups] of Object.entries({TB2:['TB2-50','TB2-39'],AppWorld:['AppWorld-70'],ALFWorld:['ALFWorld-80']})) {
  const arms={};
  for(const arm of ['hld','recuris']) {
    const rs=data.records.filter(r=>groups.includes(r.group)&&r.arm===arm);
    const sum=(get)=>rs.reduce((n,r)=>n+(get(r)||0),0);
    const events={};for(const r of rs)for(const [k,n] of Object.entries(r.events))events[k]=(events[k]||0)+n;
    const roles={};for(const r of rs)for(const [k,n] of Object.entries(r.completed_roles))roles[k]=(roles[k]||0)+n;
    const allDone=rs.filter(r=>r.final?.goals?.done && Object.keys(r.final.goals).every(k=>k==='done'));
    arms[arm]={runs:rs.length,passed:sum(r=>r.score===1),events,roles,
      memories:sum(r=>r.final?.memories),memory_bound:sum(r=>r.final?.memory_effects?.bound_actions),memory_changed:sum(r=>r.final?.memory_effects?.changed_actions),
      final_critic_accept:sum(r=>['accept','accepted','public_review_accepted'].includes(r.final?.critic_decision)),
      goals_all_done:allDone.length,all_done_scored_fail:allDone.filter(r=>r.score===0).length,all_done_unscored:allDone.filter(r=>r.score==null).length,
      requests_after_first_review:sum(r=>r.requests_after_first_review),completed_requests:sum(r=>r.requests_completed)};
  }
  reports[name]=arms;
}
assert.equal(reports.TB2.hld.passed,52);assert.equal(reports.TB2.recuris.passed,51);
assert.equal(reports.AppWorld.hld.passed,57);assert.equal(reports.AppWorld.recuris.passed,51);
assert.equal(reports.ALFWorld.hld.passed,80);assert.equal(reports.ALFWorld.recuris.passed,80);
fs.writeFileSync(path,JSON.stringify(data,null,2));
fs.writeFileSync(new URL('./current-summary.json',import.meta.url),JSON.stringify(reports,null,2));
console.log(JSON.stringify({selected_runs:612,missing_logs:0,score_reconciliation:'passed',bytes_scanned:data.records.reduce((s,r)=>s+r.log_bytes,0)}));
