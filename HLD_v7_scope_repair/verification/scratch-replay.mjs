import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {actionKey} from '../src/policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {comparisonFamily} from '../src/route-receipts.mjs';

const load=name=>JSON.parse(gunzipSync(readFileSync(new URL('fixtures/'+name,import.meta.url))));
const task='parent/cobol-modernization';
const trials=load('archived-repeat-arguments.json.gz').trials;
const actions=trials[task];
const archive=load('archived-receipts.json.gz')[task];
assert.equal(archive.sha256,'8f46c83dda287236ddd962dcd28b75b4bbde71af3b852a9266b8237ddac556e5');
assert.equal(actions.sha256,archive.sha256);

// A static fork at each conventional refusal. Re-submit a soft warning,
// or provide a cited sampling reason, to keep the recorded suffix comparable.
export function replay(Planner=SemanticPlanner,family=comparisonFamily) {
  const planner=new Planner({semanticPlannerEnabled:true,explorationEnabled:true});
  const events=[],families=new Set(), keys=new Set(),citations={};
  for(let n=41;n<=86;n++) {
    const id='E'+n, step=actions.rows[id];
    const row={...archive.rows.find(r=>r.id===id),arguments:step.arguments};
    const call={name:row.tool,arguments:step.arguments,callId:row.callId};
    assert.equal(actionKey(call),row.key);
    if(n<86){keys.add(row.key);families.add(family(call.arguments));}
    else assert.ok(!families.has(family(call.arguments)));
    if(step.active!==planner.state.active) {
      if(!planner.state.routes.some(r=>r.id===step.active))planner.state.routes.push({
        id:step.active,steps:[],executions:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
      planner.select(step.active,n,{reason:'archived route'});
    }
    for(const [verdict,ids,route] of step.monitor) {
      if(route===step.active && ids.length && ids.every(i=>citations[i]))
        planner.monitor({verdict,evidence_ids:ids,reason:'archived verdict',next_check:'independent measurement'},citations,step.obligation);
    }
    const decision=planner.before(call,row.before,step.obligation);
    if(decision) {
      assert.equal(decision.reason,'route_check_repeated');
      const requiresReason=decision.instruction.includes('kz_strategy');
      const proposed=requiresReason?{tool:'bash',arguments:step.arguments,
        evidence_ids:[decision.evidence_ids.at(-1)],strategy_adjustment:'Repeat the same input to test reproducibility.'}:null;
      assert.equal(planner.before(call,row.before,step.obligation,proposed),null);
      events.push({id,kind:requiresReason?'cited_retry':'first_advisory',decision});
    }
    planner.dispatch(call);
    planner.observe(row,step.obligation);
    citations[id]=row;
    if(planner.drain().some(e=>e.event==='semantic_receipt_plateau'))events.push({id,kind:'plateau'});
  }
  return {journal_sha256:archive.sha256,first:'E41',last:'E86',historical_score:actions.score,
    original_keys:keys.size,repeat_families:families.size,independent_comparison_admitted:!events.some(e=>e.id==='E86'),events};
}

if(process.argv.includes('--write')) {
  const {SemanticPlanner:Prior}=await import('../../HLD_v7_evidence_repair/src/semantic-planner.mjs');
  const {comparisonFamily:priorFamily}=await import('../../HLD_v7_evidence_repair/src/route-receipts.mjs');
  const feature=new URL('../src/route-receipts.mjs',import.meta.url);
  const impact={indexed_bash_arguments:0,changed_by_trajectory:{}};
  for(const [name,trial] of Object.entries(trials)) {
    const args=Object.values(trial.rows??{}).map(r=>r.arguments).filter(a=>typeof a?.command==='string');
    impact.indexed_bash_arguments+=args.length;
    const changed=args.filter(a=>priorFamily(a)!==comparisonFamily(a)).length;
    if(changed)impact.changed_by_trajectory[name]=changed;
  }
  assert.deepEqual(impact.changed_by_trajectory,{[task]:45});
  const receipt={scope:'Real proposals/outcomes, unchanged historical branch, synthetic cited continuation after a gate. No shell or model calls.',
    feature_sha256:createHash('sha256').update(readFileSync(feature)).digest('hex'),impact,prior:replay(Prior,priorFamily),candidate:replay()};
  writeFileSync(new URL('scratch-replay.json',import.meta.url),JSON.stringify(receipt,null,2)+'\n');
  for(const [name,r] of Object.entries({prior:receipt.prior,candidate:receipt.candidate}))
    console.log(name,r.repeat_families,r.events.map(e=>e.id+' '+e.kind).join(', '));
}
