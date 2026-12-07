import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {SemanticPlanner as Prior} from '../../../HLD_v7_evidence_repair/src/semantic-planner.mjs';
import {SemanticPlanner as Current} from '../../src/semantic-planner.mjs';
import {advanceReceiptWindow} from '../../src/route-receipts.mjs';

const load = n => JSON.parse(gunzipSync(readFileSync(new URL('../fixtures/'+n+'.json.gz',import.meta.url))));
const receipts = load('archived-receipts'), alarms = load('archived-monitor');
const metadata = load('archived-repeat-arguments').trials;
const results = {scope:'Historical stalled verdict admission on an identical prefix, restored route and tail. Missing proof/goal context remains empty. No archived operation or model was executed.',cases:0,groups:{},differences:[]};
for(const [id,rows] of Object.entries(alarms)) {
  assert.equal(metadata[id].sha256,receipts[id].sha256);
  const group = id.split('/')[0]+'/'+metadata[id].score;
  const stats = results.groups[group]??={alerts:0,prior:0,candidate:0};
  results.cases++;
  for(const alarm of rows) {
    stats.alerts++;
    if(!alarm.active)continue;
    const observed=receipts[id].rows.slice(0,alarm.at);
    const seen=Object.fromEntries(observed.filter(r=>r.id).map(r=>[r.id,r]));
    const window=observed.reduce((w,r)=>advanceReceiptWindow(w,r),null);
    const decisions={};
    for(const [arm,Planner] of [['prior',Prior],['candidate',Current]]) {
      const planner=new Planner({semanticPlannerEnabled:true,explorationEnabled:true});
      planner.state.active=alarm.active;
      planner.state.routes=[{id:alarm.active,evidence_ids_observed:alarm.tail}];
      planner.state.receiptWindow=structuredClone(window);
      planner.monitor({verdict:'stalled',evidence_ids:alarm.evidence_ids,
        reason:'Archived stalled verdict',next_check:'Archived proposed check'},seen);
      decisions[arm]=planner.state.pending?.kind==='monitor_stalled';
      stats[arm]+=Number(decisions[arm]);
    }
    if(decisions.prior!==decisions.candidate)results.differences.push({id,after:observed.at(-1)?.id,...decisions});
  }
}
assert.equal(results.cases,58);
writeFileSync(new URL('alert-regression.json',import.meta.url),JSON.stringify(results,null,2)+'\n');
console.log(JSON.stringify(results));
