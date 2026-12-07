import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, realpath, rmdir, unlink, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {parseArgs} from 'node:util';
import {FullTask} from '../../src/full-task.mjs';
import {Policy} from '../../src/policy.mjs';
import {collectCountMeasurements,FULL_INSTRUCTION} from '../../src/full-integration.mjs';
import {SEMANTIC_INSTRUCTION,semanticTaskInstruction} from '../../src/semantic-planner.mjs';
import {dependencyState} from '../../src/workspace.mjs';
import {parseRoleOutput} from '../../src/roles.mjs';
import {modules,treeDigest} from '../tree-digest.mjs';

const url = part => new URL(part,import.meta.url);
const read = async part => JSON.parse(await readFile(url(part),'utf8'));
const sha = text => createHash('sha256').update(text).digest('hex');
const artifact = await read('e60-artifact.json');
const goalArchive=(await read('../fixtures/goal-proofs.json'))[artifact.task];
const original=goalArchive.rows.E60;
assert.equal(goalArchive.kz_sha256,artifact.journal_sha256);
assert.equal('file:'+sha(String(artifact.original_mode)+artifact.contents),original.dependenciesAfter[artifact.artifact]);
const baseline=await read('../../../HLD_v7_scope_repair/verification/snippets/model-receipts/bn-fit-modify-candidate-measurement.request.json');
const system=SEMANTIC_INSTRUCTION+'\n'+semanticTaskInstruction(FULL_INSTRUCTION);
assert.equal(system,baseline.request.system);
const sourceTree=treeDigest(await modules(url('../../src/')));
const {values}=parseArgs({options:{send:{type:'boolean'},round:{type:'string',default:'9'},case:{type:'string'}}});
assert.match(values.round,/^[1-9][0-9]?$/u);
const live=!!values.send;
const folder=url(values.round==='1'?'receipts/':'receipts/round-'+values.round+'/');
await mkdir(folder,{recursive:true});
const order=['unavailable','duplicate','archived',...(Number(values.round)>=4?['alternative']:[])];
assert.ok(!values.case||order.includes(values.case));
for(const variant of values.case?[values.case]:order) {
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hld-count-')));
  const name=artifact.artifact;
  if(variant!=='unavailable') {
    const contents=variant==='archived'?artifact.contents:variant==='alternative'
      ?artifact.contents.replace('D,Y\nM,R\n','D,R\nM,Y\n'):'to,from\n'+'Y,U\n'.repeat(6);
    await writeFile(path.join(root,name),contents,{flag:'wx'});
  }
  const state=await dependencyState(root,[name]);
  const deps=variant==='unavailable'?original.dependenciesAfter:{...original.dependenciesAfter,[name]:state[name]};
  // Preserve the original logical command cwd. The production reader opens a
  // local replica and checks its OS-specific mode+content dependency hash.
  const full=new FullTask({workspace:'/app',semanticPlannerEnabled:true,explorationEnabled:true}), policy=new Policy();
  full.state.taskGoal=artifact.public_task;
  assert.equal(full.state.taskGoal,JSON.parse(baseline.request.messages[0].content).task);
  full.goals.define({subgoal_plan:[goalArchive.goals.G1.definition]});
  full.goals.state.items.G1.revision=goalArchive.goals.G1.revision;
  full.state.evidenceNext=60;
  if(Number(values.round)>=5) {
    const history=await read('precutoff-input.json');
    assert.equal(history.journal_sha256,artifact.journal_sha256);
    assert.equal(history.exclusive_cutoff,'E60');
    assert.equal(deps[history.source],history.input_fingerprint);
    for(const row of history.receipts) {
      assert.ok(Number(row.id.slice(1))<60);
      assert.equal(sha(row.stdout),row.rawHashes.stdout);
      full.state.evidence[row.id]=row;
    }
  }
  const call={name:'bash',arguments:original.arguments,callId:'E60'};
  full.planner.dispatch(call);
  full.observe(call,original,original.before,original.after,deps,deps,policy,'E60');
  const [receipt]=await collectCountMeasurements(full,root);
  assert.equal(receipt.request.evidence_id,'E60');
  assert.deepEqual(await collectCountMeasurements(full,root),[]);
  if(variant!=='unavailable')await unlink(path.join(root,name));
  await rmdir(root);
  const stateView=full.goals.view();
  const [claim]=stateView.count_obligations;
  if(Number(values.round)===5 && ['archived','alternative'].includes(variant))
    assert.deepEqual(claim.unverified_input_agreement.prior_input_observations.map(r=>r.evidence_id),['E10','E44']);
  if(Number(values.round)>=6 && ['archived','alternative'].includes(variant)) {
    const compared=claim.unverified_input_agreement.comparison;
    assert.equal(compared.evidence_id,'E15');
    assert.equal(compared.shared_pair_count,variant==='archived'?6:4);
  }
  assert.equal(claim.status,{archived:'confirmed',alternative:'confirmed',duplicate:'contradicted',unavailable:'unavailable'}[variant]);
  if(variant!=='unavailable') {
    assert.equal(claim.rows,6);
    assert.equal(claim.distinct_records,variant==='duplicate'?1:6);
  }
  assert.deepEqual(full.goals.currentProofs(),[]);
  const body=structuredClone(baseline.request);
  const payload=JSON.parse(body.messages[0].content);
  // Same question, original receipt, system, format and temperature as the
  // earlier failed E60 experiment. Only the harness's actual projections differ.
  payload.current_goal_proofs=full.goals.currentProofs();
  payload.subgoals=stateView;
  body.messages[0].content=JSON.stringify(payload);
  const digest=sha(JSON.stringify(body));
  const input=new URL(variant+'.input.json',folder);
  const responseFile=new URL(variant+'.response.json',folder);
  if(!live) {
    try {await writeFile(input,JSON.stringify({sourceTree,digest,receipt,body},null,2)+'\n',{flag:'wx'});}
    catch(error) {
      if(error.code!=='EEXIST')throw error;
      assert.equal(JSON.parse(await readFile(input)).digest,digest);
    }
    console.log(variant,claim.status,claim.rows,claim.distinct_records,digest);
    continue;
  }
  const frozen=JSON.parse(await readFile(input));
  assert.equal(frozen.digest,digest);
  assert.equal(sha(JSON.stringify(frozen.body)),digest);
  let reused=false;
  for(let round=1;round<Number(values.round);round++) {
    const prior=url('receipts/'+(round===1?'':'round-'+round+'/')+variant+'.response.json');
    try {
      const response=JSON.parse(await readFile(prior));
      if(response.digest!==digest)continue;
      const oldInput=JSON.parse(await readFile(new URL(variant+'.input.json',prior)));
      assert.equal(sha(JSON.stringify(oldInput.body)),digest);
      assert.equal(response.status,'responded','Earlier identical request still has an unsettled receipt');
      console.log(variant,'identical paid response already available in round',round);
      reused=true;break;
    } catch(error){if(error.code!=='ENOENT')throw error;}
  }
  if(reused)continue;
  const entry={variant,frozenSourceTree:frozen.sourceTree,sourceTree,digest,status:'pending',started:new Date().toISOString()};
  const key=(await readFile(url('../../../.runtime-secrets/taotoken-evolution-20261123.key'),'utf8')).trim();
  try { await writeFile(responseFile,JSON.stringify(entry)+'\n',{flag:'wx'}); }
  catch(error) {
    if(error.code!=='EEXIST')throw error;
    const previous=JSON.parse(await readFile(responseFile));
    assert.equal(previous.digest,digest);
    assert.equal(previous.status,'responded');
    console.log(variant,'already completed');
    continue;
  }
  try {
    const res=await fetch('https://api.taotoken.net/token/v1/messages',{method:'POST',redirect:'error',
      headers:{'content-type':'application/json','anthropic-version':'2023-06-01','x-api-key':key},
      body:JSON.stringify(body),signal:AbortSignal.timeout(105000)});
    entry.http=res.status;
    if(!res.ok)throw Error('HTTP '+res.status);
    const answer=await res.json();
    Object.assign(entry,{status:'responded',model:answer.model,id:answer.id,usage:answer.usage,
      output:answer.content.filter(b=>b.type==='text').map(b=>b.text).join(''),stop_reason:answer.stop_reason});
    try {entry.parsed=parseRoleOutput(entry.output);} catch {entry.protocol_error='Invalid response format';}
  } catch(error) {entry.error=error.message;entry.status=entry.http?'http_or_response_error':'transport_unknown';}
  entry.finished=new Date().toISOString();await writeFile(responseFile,JSON.stringify(entry,null,2)+'\n');
  console.log(variant,entry.status,entry.usage);
  if(entry.status!=='responded')throw Error('Unsettled or rejected request, see receipt');
}
