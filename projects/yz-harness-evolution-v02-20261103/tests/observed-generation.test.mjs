import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {makeObservedCut} from '../repair-demo.mjs';
import {diagnoseFrozenCuts,proposeObserved,observedPolicy} from '../observed-evolution.mjs';
import {freezeCuts,sourceLock,write,read,hash,verifyCandidate,promotionDecision} from '../evolution.mjs';
import {SUZController} from '../yz_source/src/controller.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const root=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const runtime=path.join(root,'yz_source');
function sandbox(t){
  const parent=path.join(root,'.test-tmp');fs.mkdirSync(parent,{recursive:true});
  const folder=fs.mkdtempSync(path.join(parent,'observed-generation-'));
  t.after(()=>fs.rmSync(folder,{recursive:true,force:true}));return folder;
}
function frozen(t,specs){
  const folder=sandbox(t);
  const inputs=specs.map(({task,options={},split='development',label='normal',mutate},i)=>{
    const cut=makeObservedCut(task,options);mutate?.(cut);
    const p=path.join(folder,`cut-${i}.json`);write(p,cut);return {path:p,split,label};
  });
  const destination=path.join(folder,'frozen');freezeCuts(inputs,destination);
  return {folder,manifest:path.join(destination,'manifest.json')};
}
function changeFrozen(manifest,index,mutator){
  const m=read(manifest),p=path.resolve(path.dirname(manifest),m.rows[index].path),cut=read(p);
  mutator(cut,m.rows[index]);write(p,cut);m.rows[index].sha256=hash(fs.readFileSync(p));write(manifest,m);
}

test('legacy correlation diagnosis abstains instead of generating another ungrounded strategy',()=>{
  const legacy={kind:'historical_diagnosis',attempts:[{benchmark:'osworld',periodic_reviews:100,same_step_progress:100}]};
  assert.deepEqual(proposeObserved(legacy,sourceLock(runtime).sha256),[]);
});

test('exact-cut generation uses development tasks only and explicitly excludes synthetic by default',t=>{
  const {manifest}=frozen(t,[{task:'synthetic-development'},{task:'synthetic-holdout',split:'holdout'}]);
  const diagnosis=diagnoseFrozenCuts(manifest,runtime),runtimeHash=sourceLock(runtime).sha256;
  assert.ok(diagnosis.rows.every(r=>r.synthetic&&r.eligible&&r.execution_receipt_status==='unknown'));
  assert.deepEqual(proposeObserved(diagnosis,runtimeHash),[]);
  const [candidate]=proposeObserved(diagnosis,runtimeHash,{allowSynthetic:true});
  assert.deepEqual(candidate.support.map(s=>s.task_id),['synthetic-development']);
  assert.equal(candidate.synthetic,true);assert.equal(candidate.status,'mechanism_only');
  assert.equal(candidate.coverage,'synthetic_mechanism_only');
  assert.deepEqual(candidate.policy,observedPolicy('osworld'));
  assert.doesNotThrow(()=>verifyCandidate(candidate,runtime));
  const changed=structuredClone(candidate);changed.hypothesis='changed after generation';
  assert.throws(()=>verifyCandidate(changed,runtime),/candidate content drift/);
});

test('holdout-only evidence never creates a candidate, even in synthetic mechanism mode',t=>{
  const {manifest}=frozen(t,[{task:'synthetic-holdout-only',split:'holdout'}]);
  const diagnosis=diagnoseFrozenCuts(manifest,runtime);
  assert.equal(diagnosis.rows[0].eligible,true);
  assert.deepEqual(proposeObserved(diagnosis,sourceLock(runtime).sha256,{allowSynthetic:true}),[]);
});

test('completion and Critic recovery route windows cannot supply positive candidate support',t=>{
  const {manifest}=frozen(t,[
    {task:'synthetic-completion',options:{completion:true}},
    ...['review_unavailable','needs_revision'].map(phase=>({task:'synthetic-'+phase,
      mutate:cut=>{cut.state.verification.phase=phase;}}))]);
  const diagnosis=diagnoseFrozenCuts(manifest,runtime);
  assert.deepEqual(diagnosis.rows.map(r=>r.reason),['completion_pending','verification_active','verification_active']);
  assert.ok(diagnosis.rows.every(r=>r.baseline_schedule.plan&&!r.eligible));
  assert.deepEqual(proposeObserved(diagnosis,sourceLock(runtime).sha256,{allowSynthetic:true}),[]);
});

test('input drift and baseline mismatch fail before a candidate can be generated',t=>{
  const first=frozen(t,[{task:'synthetic-input-drift'}]);
  const firstManifest=read(first.manifest),input=path.resolve(path.dirname(first.manifest),firstManifest.rows[0].path);
  fs.appendFileSync(input,' ');
  assert.throws(()=>diagnoseFrozenCuts(first.manifest,runtime),/frozen input drift/);
  const second=frozen(t,[{task:'synthetic-baseline-mismatch'}]);
  changeFrozen(second.manifest,0,cut=>{cut.baseline_schedule.plan=false;});
  assert.throws(()=>diagnoseFrozenCuts(second.manifest,runtime),/baseline schedule mismatch/);
});

test('diagnosis source hash mismatch cannot be used to bind a candidate to another runtime',t=>{
  const {manifest}=frozen(t,[{task:'synthetic-source-mismatch'}]);
  const diagnosis=diagnoseFrozenCuts(manifest,runtime),hashNow=sourceLock(runtime).sha256;
  diagnosis.runtime_sha256='0'.repeat(64);
  assert.throws(()=>proposeObserved(diagnosis,hashNow,{allowSynthetic:true}),/diagnosis source mismatch/);
  assert.throws(()=>proposeObserved(diagnosis,'not-a-hash',{allowSynthetic:true}),/runtime source hash required/);
});

test('diagnosis independently rejects tasks leaked across development and holdout',t=>{
  const {manifest}=frozen(t,[{task:'synthetic-same-task'},{task:'synthetic-same-task',options:{completion:true}}]);
  const contents=read(manifest);contents.rows[1].split='holdout';write(manifest,contents);
  assert.throws(()=>diagnoseFrozenCuts(manifest,runtime),/task leaks across splits/);
});

test('already consumed same-frame deferral is excluded from strategy-generation support',t=>{
  const {manifest}=frozen(t,[{task:'synthetic-consumed',mutate:cut=>{
    const c=new SUZController({...cut.config,state:cut.state,evolutionPolicy:observedPolicy('osworld'),evolutionMode:'shadow'});
    cut.baseline_schedule=c.schedule();cut.state=c.snapshot();
  }}]);
  const diagnosis=diagnoseFrozenCuts(manifest,runtime);
  assert.equal(diagnosis.rows[0].assessment.eligible,true);
  assert.equal(diagnosis.rows[0].eligible,false);
  assert.equal(diagnosis.rows[0].reason,'existing_deferral_budget_consumed');
  assert.deepEqual(proposeObserved(diagnosis,sourceLock(runtime).sha256,{allowSynthetic:true}),[]);
});

test('synthetic generation stays non-promotable even if external receipt metadata claims real data',t=>{
  const {manifest,folder}=frozen(t,[{task:'synthetic-training'}]);
  const diagnosis=diagnoseFrozenCuts(manifest,runtime);
  const [candidate]=proposeObserved(diagnosis,sourceLock(runtime).sha256,{allowSynthetic:true});
  const claimedOffline={candidate_sha256:hash(candidate),policy_hash:candidate.policy_hash,passed:true,
    manifest_sha256:hash('fixture-only'),rows:[{task_id:'synthetic-holdout-claim',split:'holdout',label:'normal',synthetic:false,invariant_pass:true,changed:true}]};
  const result=promotionDecision(candidate,claimedOffline,null,folder);
  assert.equal(result.accepted,false);assert.ok(result.reasons.includes('synthetic_candidate_not_promotable'));
});
