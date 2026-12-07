import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {SemanticPlanner as Parent} from '../../HLD_v7_paired_repair/src/semantic-planner.mjs';
import {SemanticPlanner as Candidate} from '../src/semantic-planner.mjs';
import {advanceReceiptWindow} from '../src/route-receipts.mjs';

const fixture=name=>JSON.parse(gunzipSync(readFileSync(new URL('fixtures/'+name,import.meta.url))));
const traces=fixture('archived-receipts.json.gz'), alerts=fixture('archived-monitor.json.gz');
const summary={}, trials={};
for(const [name,trace] of Object.entries(traces)) {
  const group=name.split('/')[0];
  const stats={alerts:0,parent:0,candidate:0,added:0,removed:0};
  const rows=trace.rows;
  for(const alarm of alerts[name]) {
    stats.alerts++;
    if(!alarm.active)continue;
    const observed=rows.slice(0,alarm.at);
    const evidence=Object.fromEntries(observed.filter(row=>row.id).map(row=>[row.id,row]));
    const review={verdict:'stalled',evidence_ids:alarm.evidence_ids,reason:'historical alarm',next_check:'historical proposed check'};
    const flags=[];
    for(const Planner of [Parent,Candidate]) {
      const planner=new Planner({semanticPlannerEnabled:true,explorationEnabled:true});
      planner.state.active=alarm.active;
      planner.state.routes=[{id:alarm.active,evidence_ids_observed:alarm.tail}];
      if(Planner===Candidate)planner.state.receiptWindow=observed.reduce((w,row)=>advanceReceiptWindow(w,row),null);
      planner.monitor(review,evidence);
      flags.push(planner.state.pending?.kind==='monitor_stalled');
    }
    stats.parent+=Number(flags[0]);
    stats.candidate+=Number(flags[1]);
    stats.added+=Number(!flags[0]&&flags[1]);
    stats.removed+=Number(flags[0]&&!flags[1]);
  }
  trials[name]=stats;
  const total=summary[group]??={};
  for(const [key,value] of Object.entries(stats))total[key]=(total[key]??0)+value;
}
assert.equal(Object.keys(trials).length,58);
console.log(JSON.stringify({method:'Isolated Monitor admission with recorded active route, route-tail, evidence IDs, completed receipt prefix and identical fixed diagnostic text. Unknown historical subgoal context/proofs are left empty. Admission does not imply a route switch or changed solver decision.',summary,trials},null,2));

