import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {read,trial} from './timing-receipts.mjs';
import {auditWholeTaskProof,policiesFor,historyFamily} from './fork-selection.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

// Produces a promoted candidate only for a complete, matched development
// roster. An unexercised timing change cannot be credited with run variance.
export function selectionFor(dir) {
  const plan=read(path.join(dir,'timing-plan.json'));
  const study=read(path.join(dir,'paired-study.json'));
  const history=study.policyFamily===historyFamily;
  const policies=policiesFor(study.policyFamily);
  const identity=workflowSourceIdentity();
  assert.equal(identity.sourceHash,plan.sourceHash,'selection code and deployed source differ');
  assert.deepEqual(plan.policies,policies);
  assert.equal(study.studyId,plan.validation);
  assert.deepEqual(study.tasks,plan.tasks);
  assert.ok(Number.isFinite(Date.parse(study.createdAt)));
  assert.ok(study.tasks.length>=(history?1:2)&&study.tasks.length===new Set(study.tasks).size);
  assert.ok(Array.isArray(study.heldout)&&study.tasks.every(t=>!study.heldout.includes(t)));
  const roster=read(path.join(dir,'claimed-pending.json')).rows;
  assert.equal(roster.length,study.tasks.length*Object.keys(policies).length);
  const digest=b=>createHash('sha256').update(b).digest('hex');
  const hashFile=f=>digest(fs.readFileSync(f));
  if(history) {
    const {studyId,...spec}=study;
    const protocol=read(path.join(dir,'protocol.json'));
    assert.equal(studyId,digest(JSON.stringify(spec)),'changed development registration');
    assert.equal(study.sourceHash,plan.sourceHash);
    assert.equal(plan.mode,'develop-no-monitor');
    assert.deepEqual(protocol.timing,plan);
    assert.equal(protocol.monitorEnabled,false);
    const seen = new Set(read(new URL('./history-exposure.json',import.meta.url)));
    assert.ok(new Set(study.heldout).size===study.heldout.length &&
      study.heldout.every(t=>!seen.has(t) && !study.excluded?.includes(t) && !study.previouslyExposed?.includes(t)),
      'previously exposed held-out task');
    assert.ok(roster.every(row=>path.basename(row.job)===row.job && row.stage==='first') &&
      new Set(roster.map(row=>row.job)).size===roster.length,'non-unique development jobs');
    const cells=rows=>rows.map(r=>[r.job,r.arm,r.task]).sort();
    assert.deepEqual(cells(read(path.join(dir,'admissions.json')).rows),cells(roster),
      'Admitted jobs differ from the registered development roster');
  }
  const sourceHashes={};
  if (history) sourceHashes['history-exposure.json']=hashFile(new URL('./history-exposure.json',import.meta.url));
  for(const file of ['fit-no-monitor.mjs','timing-receipts.mjs','fork-selection.mjs'])
    sourceHashes[file]=hashFile(new URL(file,import.meta.url));
  const expectedFiles=read(path.join(dir,'ready.json')).files;
  for(const file of ['timing-plan.json','paired-study.json','claimed-pending.json','protocol.json'])
    assert.equal(hashFile(path.join(dir,file)),expectedFiles[file]);
  const proof=[];
  const attempts=new Set();
  for(const task of study.tasks) {
    const cell={};
    for(const [arm,policy] of Object.entries(policies)) {
      const rows=roster.filter(row=>row.task===task&&row.arm===arm);
      assert.equal(rows.length,1);
      const folder=path.join(dir,'jobs',rows[0].job);
      const dirs=fs.readdirSync(folder).filter(f=>fs.existsSync(path.join(folder,f,'agent','live','agent-exit.json')));
      assert.equal(dirs.length,1,'missing unique completed trial '+rows[0].job);
      if(history) assert.deepEqual(fs.readdirSync(folder,{withFileTypes:true}).filter(d=>d.isDirectory()).map(d=>d.name),
        dirs,'expected one fresh execution per development cell');
      const trialDir=path.join(folder,dirs[0]);
      const live=path.join(trialDir,'agent/live');
      const receipt=read(path.join(live,'monitor-ablation.json'));
      assert.deepEqual([receipt.arm,receipt.trialArm,receipt.monitorEnabled,receipt.plannerEnabled,receipt.criticEnabled,
        receipt.validation,receipt.task,receipt.policy],['monitor-off',arm,false,true,true,plan.validation,task,policy]);
      const measured=trial(trialDir,task,policy,plan.validation,plan.sourceHash,study.createdAt);
      if (history) assert.ok((measured.historyResponses??0)<=(measured.roles.semantic_planner?.requests??0),
        'Missing billed Planner execution for history intervention');
      const provider=fs.readFileSync(path.join(live,'provider-events.jsonl'),'utf8').trim().split('\n').map(s=>JSON.parse(s));
      const requests=provider.filter(e=>e.event==='request');
      assert.equal(requests.length,measured.requests);
      assert.ok(!requests.some(e=>e.role==='monitor'),'paid Monitor call in '+rows[0].job);
      assert.ok(!attempts.has(measured.attempt));
      attempts.add(measured.attempt);
      cell[arm]={...measured,reward:measured.score};
      proof.push({task,arm,job:rows[0].job,reward:measured.score,tokens:measured.tokens,requests:measured.requests,
        observed:measured.observed,method:plan.sourceHash,decisions:measured.decisions,
        ...(history&&{attempt:measured.attempt,divergencesFromFixed:measured.divergencesFromFixed}),
        ...(policy.version===5&&{historyResponses:measured.historyResponses,historySwitches:measured.historySwitches,
          historyFollowups:measured.historyFollowups}),
        executedChanges:measured.differentFromFixed,executedReasons:measured.executedReasons??[],
        firstExecutedFixedDivergence:measured.firstExecutedFixedDivergence??null,
        resultSha256:hashFile(path.join(trialDir,'result.json')),providerSha256:hashFile(path.join(live,'provider-events.jsonl')),
        armReceiptSha256:hashFile(path.join(live,'monitor-ablation.json'))});
    }
    for(const a of Object.keys(policies).filter(arm=>arm!=='fixed')) {
      assert.deepEqual(cell[a].config,cell.fixed.config);
      assert.deepEqual(cell[a].environment,cell.fixed.environment);
    }
  }
  const exposed=Object.fromEntries(Object.keys(policies).map(a=>[a,
    proof.filter(t=>t.arm===a&&t.executedChanges>0).map(t=>t.task)]));
  const {selected,scores,promotionAudit}=auditWholeTaskProof(proof,study.policyFamily);
  const summary={schema:history?4:study.policyFamily?3:2,...(study.policyFamily&&{policyFamily:study.policyFamily}),
    ...(history&&{developmentCampaign:fs.realpathSync(dir)}),
    scope:'Whole-task Monitor-off development, official pass count then physical tokens.',
    studyId:study.studyId,developmentTasks:study.tasks,heldout:study.heldout,sourceHash:plan.sourceHash,
    baselinePolicy:policies.fixed,selectedPolicy:policies[selected],decision:selected==='fixed'?'keep-fixed':'promote',
    selected,scores,promotionAudit,changedTasks:exposed[selected],executedExposure:exposed,evidence:proof,
    dataSha256:digest(JSON.stringify(proof)),outcomeSha256:digest(JSON.stringify(proof.map(v=>[v.task,v.arm,v.reward,v.tokens]))),
    sourceHashes};
  summary.selectionId=digest(JSON.stringify(summary));
  return summary;
}

if (process.argv[1] && import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) {
  assert.equal(process.argv.length,4,'Usage: fit-no-monitor.mjs CAMPAIGN OUTPUT');
  const [dir,output]=process.argv.slice(2).map(p=>path.resolve(p));
  const summary=selectionFor(dir);
  fs.mkdirSync(output,{recursive:true});
  const content=JSON.stringify(summary,null,2)+'\n';
  const outfile=path.join(output,'selection.json'),temp=outfile+'.'+process.pid+'.tmp';
  fs.writeFileSync(temp,content,{flag:'wx'});
  try{
    fs.linkSync(temp,outfile);
  }catch(e){
    if(e.code!=='EEXIST'||fs.readFileSync(outfile,'utf8')!==content)throw e;
  }finally{fs.unlinkSync(temp);}
  console.log(JSON.stringify({selected:summary.selected,scores:summary.scores,exposed:summary.executedExposure,selectionId:summary.selectionId}));
}
