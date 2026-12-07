// All fixtures below are fabricated parser inputs inside disposable directories.
// They exercise the importer contract, never constitute real-model evidence or
// modify an experimental/production registry. Provenance is an importer attestation.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {PolicyRegistry} from '../lib/registry.mjs';
import {policyId,BASE_POLICY} from '../yz_source/src/harness-policy.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex');
const runtime=hash('unit-test runtime'),pid=policyId(BASE_POLICY);
const temp=t=>{const p=fs.mkdtempSync(path.join(os.tmpdir(),'yz-registry-unit-'));t.after(()=>fs.rmSync(p,{recursive:true,force:true}));return p;};
function setup(t) {const dir=temp(t),r=new PolicyRegistry(path.join(dir,'registry'));r.init(runtime);return {dir,r};}
const summary=(task,signals={memory_failures:1,history_pressure:1},extra={})=>({schema_version:1,task_id:task,
  snapshot_sha256:hash(task),policy_id:pid,signals,provenance:'production_snapshot',...extra});
function candidates(r) {r.ingest(summary('train-a'));r.ingest(summary('train-b'));return r.propose();}

function write(root,name,value) {
  const bytes=typeof value==='string'?value:JSON.stringify(value);
  fs.writeFileSync(path.join(root,name),bytes);
  return {path:name,sha256:hash(bytes)};
}
function makeReport(dir,r,candidate) {
  const root=path.join(dir,'evidence');fs.mkdirSync(root);
  const parent=r.read().versions[candidate.parent];
  function side(caseId,tag,input,policy,score,task=false) {
    const request=write(root,`${caseId}-${tag}-request.json`,{fixture:true,policy:policy.policy_id});
    const response=write(root,`${caseId}-${tag}-response.json`,{fixture:true,result:score});
    const gate=write(root,`${caseId}-${tag}-gate.json`,{producer:task?'production_task_gate':'production_gate',
      input_sha256:input.sha256,response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score});
    const ledger=write(root,`${caseId}-${tag}-ledger.json`,{provenance:'real_model',settled:true,calls:1,cost:1,
      model:'unit-test-mock-model',config_sha256:hash('same mock config'),screenshot_sha256:hash('same mock image'),
      input_sha256:input.sha256,request_sha256:request.sha256,response_sha256:response.sha256,
      runtime_sha256:runtime,policy_id:policy.policy_id});
    return {input,request,response,gate,ledger};
  }
  function pair(id,a,b,task=false) {
    const input=write(root,`${id}-input.json`,{fixture:true,case:id});
    return {case_id:id,task_id:'heldout-'+id,...(!task?{kind:id==='normal'?'normal':'failure'}:{}),
      baseline:side(id,'a',input,parent,a,task),candidate:side(id,'b',input,candidate,b,task)};
  }
  return {schema_version:1,provenance:'real_model',candidate_id:candidate.id,parent_id:candidate.parent,
    runtime_sha256:runtime,evidence_root:root,cost_ratio_limit:1,
    local_cases:[pair('normal',1,1),pair('failure',0,1)],task_cases:[pair('episode',1,1,true)]};
}
function edit(report,descriptor,changes) {
  const filename=path.join(report.evidence_root,descriptor.path),value=JSON.parse(fs.readFileSync(filename));
  Object.assign(value,changes);const bytes=JSON.stringify(value);fs.writeFileSync(filename,bytes);descriptor.sha256=hash(bytes);
}

test('registry pins source and policy identity; read returns an independent value',t=>{
  const {r}=setup(t),s=r.read();assert.equal(s.versions[s.active].policy_id,pid);
  s.versions[s.active].policy.memory='condition_relevance';assert.equal(r.read().versions[s.active].policy.memory,'native');
  assert.throws(()=>r.init(hash('another runtime')),/already pinned/);
});

test('feedback requires two distinct production tasks; duplicates and synthetic feedback cannot inflate support',t=>{
  const {r}=setup(t),a=summary('one');assert.equal(r.ingest(a).duplicate,false);
  assert.equal(r.ingest(a).duplicate,true);
  r.ingest(summary('one',undefined,{snapshot_sha256:hash('later snapshot')}));
  r.ingest(summary('synthetic',undefined,{provenance:'synthetic'}));assert.deepEqual(r.propose(),[]);
  r.ingest(summary('two'));const all=r.propose();assert.equal(all.length,3);
  assert.deepEqual(all.map(v=>[v.policy.memory,v.policy.information]),[
    ['condition_relevance','native'],['native','route_relevance'],['condition_relevance','route_relevance']]);
  assert.deepEqual(r.propose(),all);assert.ok(all.every(v=>v.training_tasks.join(',')==='one,two'));
});

test('strict summary rejects added task content, conflicting snapshots and stale policy feedback',t=>{
  const {r}=setup(t),a=summary('one');r.ingest(a);
  assert.throws(()=>r.ingest({...a,text:'task answer'}),/invalid feedback/);
  assert.throws(()=>r.ingest({...a,signals:{memory_failures:2,history_pressure:1}}),/conflicting/);
  assert.throws(()=>r.ingest(summary('two',undefined,{policy_id:hash('stale')})),/differs from active/);
  assert.throws(()=>r.ingest(summary('two',{memory_failures:NaN,history_pressure:1})),/invalid feedback/);
});

test('synthetic report, missing task validation, unmatched model and lack of improvement all block activation',t=>{
  const {dir,r}=setup(t),v=candidates(r)[0],report=makeReport(dir,r,v);
  const synthetic=r.evaluate({...report,provenance:'synthetic'});assert.equal(synthetic.eligible,false);
  assert.throws(()=>r.promote(synthetic.id),/real-model/);
  assert.match(r.evaluate({...report,task_cases:[]}).reasons[0],/task-level/);
  const different=structuredClone(report);edit(different,different.local_cases[0].candidate.ledger,{model:'other model'});
  assert.match(r.evaluate(different).reasons[0],/unmatched/);
  edit(report,report.local_cases[0].candidate.ledger,{model:'unit-test-mock-model'});
  edit(report,report.local_cases[1].candidate.gate,{accepted:false,quality_score:0});
  assert.match(r.evaluate(report).reasons[0],/no strict quality/);
});

test('attested paired artifacts are checked before promotion, stale candidate rejected, rollback retains versions',t=>{
  const {dir,r}=setup(t),all=candidates(r),report=makeReport(dir,r,all[0]);
  const result=r.evaluate(report);assert.equal(result.eligible,true,JSON.stringify(result));
  const original=r.read().active;r.promote(result.id);
  assert.equal(r.read().active,all[0].id);assert.equal(Object.keys(r.read().versions).length,4);
  assert.throws(()=>r.promote(result.id),/stale/);
  assert.throws(()=>r.rollback(all[1].id),/previously active/);
  r.rollback(original);assert.equal(r.read().active,original);
  assert.deepEqual(r.read().history.map(h=>h.action),['init','promote','rollback']);
  assert.throws(()=>r.rollback(original),/already active/);
});

test('promotion rechecks immutable report artifacts and leaves the active policy unchanged on tampering',t=>{
  const {dir,r}=setup(t),v=candidates(r)[0],report=makeReport(dir,r,v),result=r.evaluate(report);
  const before=r.read();fs.appendFileSync(path.join(report.evidence_root,report.local_cases[0].candidate.response.path),'tampered');
  assert.throws(()=>r.promote(result.id),/hash mismatch/);assert.deepEqual(r.read(),before);
});

test('gate regressions, false acceptance, unsettled calls, cost growth and training leakage fail closed',t=>{
  const {dir,r}=setup(t),v=candidates(r)[0],base=makeReport(dir,r,v);
  const checks=[
    ['gate',{quality_score:0,accepted:false},/quality regression/],
    ['gate',{quality_score:1,accepted:true,false_accept:true},/false acceptance/],
    ['ledger',{settled:false},/unsettled/],
    ['ledger',{settled:true,cost:20},/cost exceeds/],
  ];
  for(const [kind,changes,pattern] of checks) {
    const report=structuredClone(base),b=report.local_cases[0].candidate;
    const original=fs.readFileSync(path.join(report.evidence_root,b[kind].path));
    edit(report,b[kind],changes);assert.match(r.evaluate(report).reasons[0],pattern);
    fs.writeFileSync(path.join(report.evidence_root,b[kind].path),original);
  }
  const leaked=structuredClone(base);leaked.local_cases[0].task_id='train-a';
  assert.match(r.evaluate(leaked).reasons[0],/leaked/);
  assert.match(r.evaluate({...base,runtime_sha256:hash('other source')}).reasons[0],/source hash/);
  assert.match(r.evaluate({...base,cost_ratio_limit:NaN}).reasons[0],/cost ratio/);
});

test('lock conflicts and failed mutation leave the registry byte-identical and never steal an existing lock',t=>{
  const {r}=setup(t),before=fs.readFileSync(r.filename,'utf8');
  fs.writeFileSync(r.lock,'another writer');assert.throws(()=>r.ingest(summary('one')),/locked/);
  assert.equal(fs.readFileSync(r.lock,'utf8'),'another writer');fs.unlinkSync(r.lock);
  assert.throws(()=>r.ingest(summary('one',undefined,{policy_id:hash('stale')})),/differs/);
  assert.equal(fs.readFileSync(r.filename,'utf8'),before);assert.equal(fs.existsSync(r.lock),false);
  assert.equal(fs.readdirSync(r.directory).filter(x=>x.endsWith('.tmp')).length,0);
});

test('artifact traversal and malformed policy archive are rejected',t=>{
  const {dir,r}=setup(t),v=candidates(r)[0],report=makeReport(dir,r,v);
  const outside=write(dir,'outside.json',{fixture:true});report.local_cases[0].candidate.response={...outside,path:'../outside.json'};
  assert.match(r.evaluate(report).reasons[0],/outside evidence/);
  const state=r.read();state.versions[state.active].policy.memory='condition_relevance';
  fs.writeFileSync(r.filename,JSON.stringify(state));assert.throws(()=>r.read(),/corrupt policy/);
});

test('task success cannot contradict its native gate and ties require at least one percent cost gain',t=>{
  const {dir,r}=setup(t),v=candidates(r)[0],report=makeReport(dir,r,v);
  edit(report,report.task_cases[0].candidate.gate,{accepted:false,quality_score:1});
  assert.match(r.evaluate(report).reasons[0],/binary production task success/);
  edit(report,report.task_cases[0].candidate.gate,{accepted:true,quality_score:1});
  edit(report,report.local_cases[1].candidate.gate,{accepted:false,quality_score:0});
  edit(report,report.task_cases[0].candidate.ledger,{cost:0.99});
  assert.match(r.evaluate(report).reasons[0],/at least 1%/);
  edit(report,report.task_cases[0].candidate.ledger,{cost:0.9});
  assert.equal(r.evaluate(report).eligible,true);
});

test('held-out excludes all seen selection tasks and ancestor training tasks across generations',t=>{
  const {dir,r}=setup(t);
  r.ingest(summary('observed-no-signal',{memory_failures:0,history_pressure:0}));
  const v=candidates(r)[0];assert.ok(v.training_tasks.includes('observed-no-signal'));
  const report=makeReport(dir,r,v);r.promote(r.evaluate(report).id);
  for(const task of ['next-a','next-b'])r.ingest(summary(task,{memory_failures:0,history_pressure:1},{policy_id:v.policy_id}));
  const next=r.propose()[0];assert.ok(next.training_tasks.includes('train-a'));
  const secondDir=path.join(dir,'second');fs.mkdirSync(secondDir);
  const second=makeReport(secondDir,r,next);second.local_cases[0].task_id='train-a';
  assert.match(r.evaluate(second).reasons[0],/leaked/);
  second.local_cases[0].task_id='observed-no-signal';
  assert.match(r.evaluate(second).reasons[0],/leaked/);
});

test('Windows atomic replace retries transient locks and preserves old state on exhaustion',{skip:process.platform!=='win32'},t=>{
  const {r}=setup(t),rename=fs.renameSync;
  let attempts=0;
  try {
    fs.renameSync=(source,destination)=>{
      if(destination===r.filename&&attempts++<2)throw Object.assign(Error('simulated indexer lock'),{code:'EPERM'});
      return rename(source,destination);
    };
    r.ingest(summary('retry'));assert.equal(attempts,3);
    const before=fs.readFileSync(r.filename,'utf8');attempts=0;
    fs.renameSync=(source,destination)=>{
      if(destination===r.filename){attempts++;throw Object.assign(Error('persistent simulated lock'),{code:'EBUSY'});}
      return rename(source,destination);
    };
    assert.throws(()=>r.ingest(summary('exhausted')),/persistent simulated lock/);
    assert.equal(attempts,8);assert.equal(fs.readFileSync(r.filename,'utf8'),before);
    assert.equal(fs.existsSync(r.lock),false);
  } finally {fs.renameSync=rename;}
});
