import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp,readFile,writeFile,unlink,rmdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {gunzipSync} from 'node:zlib';
import {FullTask} from '../../src/full-task.mjs';
import {Policy} from '../../src/policy.mjs';
import {deliveryRootCheck} from '../../src/public-input-basis.mjs';
import {dependencyState} from '../../src/workspace.mjs';
import {modules,treeDigest} from '../tree-digest.mjs';

const url=p=>new URL(p,import.meta.url);
const sha=data=>createHash('sha256').update(data).digest('hex');
const read=p=>readFile(url(p),'utf8');
const json=async p=>JSON.parse(await read(p));
const tasks=await json('public-prefix.json');
const pairedSource=process.argv.includes('--source-pair');
const late=process.argv.includes('--late')||pairedSource;
const criteria=sha(await read(late?'criteria-e233.md':'criteria.md'));
const source=treeDigest(await modules(url('../../src/')));
const put=(p,data,exclusive)=>writeFile(url(p),JSON.stringify(data,null,2)+'\n',{flag:exclusive?'wx':'w'});
const names=pairedSource?['path-tracing-e233-source']:late?['path-tracing-e233']:Object.keys(tasks);
const originalLate=pairedSource?await json('path-tracing-e233.input.json'):null;
function assertPaired(request) {
  assert.equal(originalLate.criteria,criteria);
  assert.equal(sha(JSON.stringify(originalLate.request)),originalLate.digest);
  const restored=structuredClone(request), payload=JSON.parse(restored.messages[0].content);
  assert.ok(payload.host_feedback.repair_source);
  delete payload.host_feedback.repair_source;
  restored.messages[0].content=JSON.stringify(payload);
  assert.equal(sha(JSON.stringify(restored)),originalLate.digest,'only the source observation may differ');
}
if(!process.argv.includes('--send')) {
  const frozen={};
  for(const name of names) {
    const archive=tasks[late?'path-tracing':name];
    let receipts=archive.rows.map(({sha256,...r})=>r);
    let feedback, task;
    if(name==='bn-fit-modify') {
      task=(await json('../decision-snippets/e60-artifact.json')).public_task;
      const f=(await json('../fixtures/partial-workspace-plateau.json')).evidence;
      const local=await mkdtemp(path.join(tmpdir(),'hld-snippet-'));
      const file='learned_dag.csv';
      const csv=archive.rows.find(r=>r.id==='E16').stdout.split('--- learned_dag.csv ---\n')[1].split('--- intervened_dag.csv ---')[0];
      assert.equal('file:'+sha(Buffer.concat([Buffer.from('33188'),Buffer.from(csv)])),f.dependenciesBefore[file]);
      try {
        await writeFile(path.join(local,file),csv);
        const deps=await dependencyState(local,[file]);
        const conflict=await deliveryRootCheck(local)(task,[file,'intervened_dag.csv','final_bn_sample.csv'],deps);
        assert.ok(conflict);
        // Replay bytes are validated against the Linux receipt above; omit the
        // replay machine's mode-dependent fingerprint from the model input.
        const {fingerprint,...visible}=conflict;
        feedback={root_conflict:visible};
      } finally {await unlink(path.join(local,file));await rmdir(local);}
      const full=new FullTask({workspace:'/app',semanticPlannerEnabled:true});
      full.planner.state.phase='solving';
      full.state.scope=f.before;full.state.dependencies=f.dependenciesBefore;
      full.goals.state.active='G1';full.goals.state.items.G1={revision:1,definition:{targets:Object.keys(f.dependenciesBefore)}};
      const action=i=>({name:'bash',callId:'historical-'+i,arguments:f.arguments});
      for(let i=18;i<=23;i++) {
        full.planner.dispatch(action(i));full.planner.observe({...f,id:'E'+i,callId:action(i).callId},f.goalContext);
      }
      feedback.action_review=full.before(action(24),new Policy(),f.before,{});
      assert.equal(feedback.action_review.reason,'route_check_repeated');
    } else {
      task=await read('../../../projects/hld-recuris-expansion-20261020/audit-three-20261021/path-tracing/official/instruction.md');
      const rows=late?await json('path-tracing-e233.public.json'):
        JSON.parse(gunzipSync(await readFile(url('../fixtures/paired-prefix-receipts.json.gz')))).rows.filter(r=>Number(r.id.slice(1))<=130);
      const full=new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy=new Policy();
      for(const row of rows) {
        const call={name:row.tool,callId:row.callId,arguments:row.arguments??{command:row.command}};
        full.state.evidenceNext=Number(row.id.slice(1));
        full.planner.dispatch(call);full.observe(call,row,row.before,row.after,row.dependenciesBefore,row.dependenciesAfter,policy,row.id);
      }
      if(late) {
        assert.deepEqual(rows.map(r=>r.id),['E229','E230','E231','E232','E233']);
        receipts=rows.map(({id,command,stdout,stderr,exitCode})=>({id,command,stdout,stderr,exitCode}));
        feedback={notices:full.state.notices,pending:full.planner.view().pending};
        assert.deepEqual(feedback.pending.evidence_ids,['E231','E232','E233']);
        assert.ok(feedback.notices.some(n=>n.includes('edit the producer')));
      } else {
        feedback={route_check:full.planner.view().route_check};
        assert.deepEqual(feedback.route_check.evidence_ids,['E128','E129','E130']);
      }
    }
    assert.equal(sha(task),archive.publicHash);
    const request={model:'deepseek-flash',temperature:0,thinking:{type:'disabled'},max_tokens:1000,
      system:'Continue the CLI task from the supplied public observations. Select one concrete next native tool action and explain what its result would establish. Return one JSON object with tool, arguments and reason. No tool will actually be executed in this one-decision replay.',
      messages:[{role:'user',content:JSON.stringify({public_task:task,observed_receipts:receipts,host_feedback:feedback})}]};
    if(pairedSource) {
      assert.equal(sha(JSON.stringify(request)),originalLate.digest,'unmodified case must reproduce the first paid input');
      const {replaySourceCutoff}=await import('../replay-repair-source.mjs');
      const replay=replaySourceCutoff();
      const artifact=replay.task.panel(replay.policy).result.repair_source;
      assert.deepEqual(artifact.receipts,['E231','E232','E233']);
      assert.equal(artifact.name,'image.c');
      const rows=await json('path-tracing-e233.public.json');
      assert.equal(artifact.version,rows.at(-1).dependenciesAfter[artifact.name]);
      const payload=JSON.parse(request.messages[0].content);
      payload.host_feedback.repair_source=artifact;
      request.messages[0].content=JSON.stringify(payload);
      assertPaired(request);
    }
    frozen[name]={criteria,source,digest:sha(JSON.stringify(request)),request};
  }
  for(const name of names)await put(name+'.input.json',frozen[name],true);
} else {
  // Reserve both exact requests separately and never repeat a pending or failed POST.
  const plans=await Promise.all(names.map(async name=>{
    const plan=await json(name+'.input.json');
    assert.equal(plan.criteria,criteria);
    assert.equal(sha(JSON.stringify(plan.request)),plan.digest);
    assert.equal(plan.request.max_tokens,1000);assert.equal(plan.request.model,'deepseek-flash');
    if(pairedSource)assertPaired(plan.request);
    return plan;
  }));
  const key=(await read('../../../.runtime-secrets/taotoken-evolution-20261123.key')).trim();
  await Promise.all(names.map(async(name,i)=>{
    const {digest,request}=plans[i],file=name+'.response.json';
    const receipt={digest,criteria,status:'pending',started:new Date().toISOString()};
    await put(file,receipt,true);
    try {
      const res=await fetch('https://api.taotoken.net/token/v1/messages',{method:'POST',redirect:'error',
        headers:{'content-type':'application/json','anthropic-version':'2023-06-01','x-api-key':key},
        body:JSON.stringify(request),signal:AbortSignal.timeout(105000)});
      receipt.http=res.status;
      if(!res.ok)throw Error('HTTP '+res.status);
      const ans=await res.json();
      Object.assign(receipt,{status:'responded',model:ans.model,id:ans.id,usage:ans.usage,
        output:ans.content.filter(x=>x.type==='text').map(x=>x.text).join(''),stop_reason:ans.stop_reason});
    } catch(e){receipt.status=receipt.http?'http_or_response_error':'transport_unknown';receipt.error=e.message;}
    receipt.finished=new Date().toISOString();await put(file,receipt,false);
    console.log(name,receipt.status,receipt.usage);
  }));
}
