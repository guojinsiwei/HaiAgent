import assert from 'node:assert/strict';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';
import {FullTask} from '../src/full-task.mjs';
import {actionKey} from '../src/policy.mjs';

const load=name=>{
  const bytes=readFileSync(new URL('./fixtures/'+name,import.meta.url));
  return JSON.parse(name.endsWith('.gz') ? gunzipSync(bytes) : bytes);
};
const trial='current/raman-fitting';
const receipts=load('archived-receipts.json.gz')[trial];
const actions=load('archived-repeat-arguments.json.gz').trials[trial];
const original=load('raman-monitor-reviews.json');
const detailed=load('raman-e51-evidence.json');
for(const digest of [actions.sha256,original.journalHash,detailed.source_sha256])assert.equal(digest,receipts.sha256);

function replay(check) {
  const task=new FullTask({workspace:'/app',semanticPlannerEnabled:true,explorationEnabled:true});
  const planner=task.planner, seen={}, judged=[];
  for (const [index,source] of receipts.rows.entries()) {
    const step=actions.rows[source.id];
    const row={...source,...(step?.arguments?{arguments:step.arguments}:{})};
    const route=step?.active??row.semanticRoute;
    if (route && planner.state.active!==route) {
      if (!planner.state.routes.some(r=>r.id===route))
        planner.state.routes.push({id:route,steps:[],status:'ready',executions:0,complete_observations:0,
          public_checks:0,evidence_ids_observed:[]});
      planner.select(route,index,{reason:'archived route'});
    }
    const call={name:row.tool,arguments:row.arguments??{},callId:row.callId};
    if (row.tool==='bash' && step?.arguments) assert.equal(actionKey(call),row.key);
    if (row.id) {seen[row.id]=row;planner.dispatch(call);}
    planner.observe(row,step?.obligation??null);
    task.state.evidence=seen;
    task.state.evidenceNext=index+2;
    task.state.scope=row.after;
    const excerpt=original.reviews.find(review=>review.after_count===index+1);
    if (!excerpt) continue;
    const supplied=Object.fromEntries(excerpt.supplied_ids.map(id=>[id,seen[id]]));
    const plateau=task.monitorPlateau();
    if(row.id==='E51')check?.(task,plateau,supplied);
    const applied=task.acceptMonitor({...excerpt.review,memories:[]},supplied,{},plateau);
    judged.push({after:row.id,plateau,verdict:applied.verdict,scope:applied.progress_scope});
  }
  return judged;
}

test('the next scheduled Raman review sees the earlier fitting plateau once and keeps the genuine local observations',()=>{
  const reviews=replay((task,plateau)=>{
    const input={prior:{journal:receipts.sha256,fields:{}},
      candidate:{journal:receipts.sha256,fields:{recent_measurement_plateau:plateau}}};
    const output=new URL('./snippets/raman-monitor-input.json',import.meta.url);
    if(process.argv.includes('--write-input')) {
      mkdirSync(new URL('.',output),{recursive:true});
      writeFileSync(output,JSON.stringify(input,null,2)+'\n');
    }
    assert.deepEqual(JSON.parse(readFileSync(output)),input);
    assert.deepEqual(plateau.evidence_ids,['E31','E42']);
    assert.equal(plateau.equal_receipts,12);
    assert.equal(plateau.workspace_at_review,'changed_or_unknown');
    assert.ok(detailed.rows.E45.stdout.includes('fields'));
    assert.ok(detailed.rows.E48.stdout.includes('competing feature'));
    const restored=new FullTask(task.config,structuredClone(task.snapshot()));
    assert.deepEqual(restored.monitorPlateau(),plateau);
  });
  assert.deepEqual(reviews.map(r=>r.after),['E7','E27','E51','E72','E95','E116']);
  assert.ok(reviews.every(r=>r.verdict==='progress'));
  assert.deepEqual(reviews.filter(r=>r.plateau).map(r=>[r.after,r.scope]),[['E51','cited_observations_only']]);
});

test('reusing only old identical readings cannot establish progress after writing a file',()=>{
  replay((task,plateau,supplied)=>{
    const restored=new FullTask(task.config,structuredClone(task.snapshot()));
    const review=restored.acceptMonitor({verdict:'progress',reason:'These samples prove the target.',
      evidence_ids:['E40','E42'],memories:[]},supplied,{},plateau);
    assert.equal(review.verdict,'uncertain');
    assert.equal(review.reported_verdict,'progress');
    assert.equal(restored.monitorPlateau(),null);
  });
});

test('a new goal, a newer proof for the recorded goal, or expiration of an unscoped sample prevents stale prompts',()=>{
  replay((task,plateau)=>{
    const restored=new FullTask(task.config,structuredClone(task.snapshot()));
    for (const row of receipts.rows.slice(51,106)) restored.state.evidence[row.id]=structuredClone(row);
    restored.trimEvidence();
    assert.equal(Object.hasOwn(restored.state.evidence,'E42'),false);
    assert.equal(restored.monitorPlateau(),null);
    restored.planner.state.receiptGuard.obligation='G1@1';
    assert.equal(restored.monitorPlateau(),null);
    restored.goals.state.items.G1={revision:1,status:'pending'};
    restored.goals.state.active='G1';
    assert.deepEqual(restored.monitorPlateau().evidence_ids,plateau.evidence_ids);
    Object.assign(restored.goals.state.items.G1,{status:'check_passed',proof:{revision:1,evidence:'E51',dependencies:{}}});
    assert.equal(restored.monitorPlateau(),null);
  });
});
