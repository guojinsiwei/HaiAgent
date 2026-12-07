import {readFileSync,writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {comparisonFamily} from '../src/route-receipts.mjs';
import {actionKey} from '../src/policy.mjs';

const fixture=name=>JSON.parse(gunzipSync(readFileSync(new URL('fixtures/'+name,import.meta.url))));
const archive=fixture('archived-repeat-arguments.json.gz');
const receipts=fixture('archived-receipts.json.gz');
const out={scope:'58 frozen candidate/parent/V7 trajectories on 25 distinct tasks. Isolated replay for each >=6 consecutive identical tracked-scope, exit and output window, including the immediately following recorded foreground proposal if available. Full original tool arguments; journal SHA validated. Stable action keys sanity-checked for all original Bash proposals. Counts describe possible intervention in fixed histories, not token savings or score effects.',assumptions:'Reuses archived route IDs and switches, observed subgoal focus/revisions when available, and necessary-retry/stalled monitor labels with cited IDs in each window. No paid calls, shell execution, new route choice, or alternate outcome. A pre-window Monitor cannot be fully reconstructed. When an advisory refusal is returned, repeat once on the same state; when reason is required, supply a synthetic deliberate kz_strategy reason and matching evidence ID and assert the production route hook allows it. Record the original outcome in both cases. Historical goal proofs not regenerated. Recovery and other production gates outside SemanticPlanner.before are not attributed to this new guard.',prior_gate_source_sha256:archive.prior_gate_source_sha256,summary:{},trials:{}};
for(const [name,d] of Object.entries(archive.trials)){
 const [group,task]=name.split('/');
 const id=group+'/'+task;const key=group+'/'+d.score;
 const sum=out.summary[key]??={trials:0,receipt_window_trials:0,window_count:0,same_family_six_trials:0,advised_trials:0,require_reason_trials:0,advised_windows:0,require_reason_windows:0,actual_first_advisories:0,explicit_reasons_before:0,explicit_reasons_after:0,advisories_before:0};
 sum.trials++;
 const item=out.trials[id]={sha256:d.sha256,score:d.score,windows:[]};assert.equal(receipts[id].sha256,d.sha256,id);if(!d.windows?.length)continue;
 sum.receipt_window_trials++;
 for(const {first,last,prior_reason_requests,prior_first_advisories} of d.windows){
  const trace=receipts[id].rows, a=trace.findIndex(r=>r.id===first),b=trace.findIndex(r=>r.id===last);
  const frames=trace.slice(a,b+2);
  const p=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticReconnaissanceSteps:6,semanticMaxRoutes:12});
  const evidence={};const w={first,last,prior_reason_requests,prior_first_advisories,receipt_count:b-a+1,source_complete:true,action_keys_checked:0,distinct_families:0,max_consecutive_family:0,first_advisories:[],reason_required:[]};const families=new Set();
  sum.window_count++;
  for(const source of frames){
   const d=archive.trials[id].rows[source.id];if(!d?.arguments){if(source.id&&source.tool==='bash')w.source_complete=false;continue;}
   const r={...source,arguments:d.arguments};
   const act={name:r.tool,arguments:d.arguments,callId:r.callId};
   if(r.tool==='bash'&&r.key){assert.equal(actionKey(act),r.key,id+'/'+r.id);w.action_keys_checked++;}
   const active=d.active;
   if(active && active!==p.state.active){
    if(!p.state.routes.some(r=>r.id===active))p.state.routes.push({id:active,steps:['archived route'],status:'ready',executions:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
    p.select(active,Number(r.id.slice(1)),{reason:'archived selected route'});
   }
   for(const [verdict,ids,when] of d.monitor??[]){
    if(when===p.state.active&&ids.length&&ids.every(id=>evidence[id]))
     p.monitor({verdict,evidence_ids:ids,reason:'archived monitor judgment',next_check:'archived discriminating check'},evidence,d.obligation);
   }
   if(p.state.active){
    const decision=p.before(act,r.before,d.obligation);
    if(decision?.reason==='route_check_repeated'){
     if(decision.instruction.includes('kz_strategy')){
      w.reason_required.push(r.id);
      const bypass=p.before(act,r.before,d.obligation,{tool:r.tool,arguments:d.arguments,strategy_adjustment:'Independently repeat this measurement.',evidence_ids:[decision.evidence_ids.at(-1)]});
      assert.equal(bypass,null,id+'/'+r.id);
     }else{
      w.first_advisories.push(r.id);assert.equal(p.before(act,r.before,d.obligation),null,id+'/'+r.id);
     }
    }
   }
   p.dispatch(act);p.observe(r,d.obligation);evidence[r.id]=r;
   if(Number(r.id.slice(1))<=Number(last.slice(1))){
    families.add(comparisonFamily(d.arguments));w.max_consecutive_family=Math.max(w.max_consecutive_family,p.state.receiptWindow?.family_count??0);
   }
  }
  w.distinct_families=families.size;w.sample_family_confirmation=w.max_consecutive_family>=6;
  sum.advised_windows+=Number(!!w.first_advisories.length);sum.require_reason_windows+=Number(!!w.reason_required.length);
  sum.actual_first_advisories+=w.first_advisories.length;sum.explicit_reasons_before+=prior_reason_requests;sum.explicit_reasons_after+=w.reason_required.length;sum.advisories_before+=prior_first_advisories;
  item.windows.push(w);
 }
 sum.same_family_six_trials+=Number(item.windows.some(w=>w.sample_family_confirmation));sum.advised_trials+=Number(item.windows.some(w=>w.first_advisories.length));sum.require_reason_trials+=Number(item.windows.some(w=>w.reason_required.length));
}
assert.equal(Object.keys(out.trials).length,58);
assert.ok(Object.values(out.trials).every(t=>t.windows.every(w=>w.source_complete)));
writeFileSync(new URL('repeat-gate-replay.json',import.meta.url),JSON.stringify(out,null,2)+'\n');
console.log(JSON.stringify(out.summary));for(const[k,v]of Object.entries(out.trials))if(v.windows.length)console.log(k,v.windows.map(w=>w.first+'/'+w.last+'='+w.max_consecutive_family+':'+w.first_advisories.length+'/'+w.reason_required.length).join(' '));
