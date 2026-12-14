import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {auditForkRecords,auditWholeTaskProof,independentPolicies,independentFamily} from '../evolution/fork-selection.mjs';
import {verifyPromotion} from '../evolution/verify-promotion.mjs';
import {proposeForks} from '../evolution/next-forks.mjs';

const reason='repeated_route_reads';
function proof(tasks) {
  return tasks.flatMap(([task,base,after,tokens,arm='read2'])=>Object.keys(independentPolicies).map(name=>{
    const changed=name===arm;
    return {task,arm:name,reward:changed?after:base,tokens:changed?tokens:100,
      executedReasons:changed?[arm==='check2'?'repeated_failed_check':reason]:[],executedChanges:Number(changed)};
  }));
}
const audit=tasks=>auditWholeTaskProof(proof(tasks),independentFamily);
test('a learned decision can win independently without rewarding a second unobserved intervention',()=>{
  const wins=[['a',0,1,250],['b',0,1,500]];
  assert.equal(audit(wins).selected,'read2');
  assert.equal(audit([...wins,['c',1,0,1]]).selected,'fixed');
  assert.equal(audit([['a',1,1,80,'check2'],['b',1,1,70,'check2']]).selected,'check2');
  const rows=proof(wins);
  rows[1].executedReasons=['repeated_failed_check'];
  assert.throws(()=>auditWholeTaskProof(rows,independentFamily),/undeclared/);
  assert.throws(()=>auditWholeTaskProof(proof(wins).slice(1),independentFamily),/Invalid outcome/);
});
test('unexercised outcomes, cheap failures or large losses on exercised failures cannot promote a policy',()=>{
  const cheaper=[['a',1,1,80],['b',1,1,90]];
  assert.equal(audit(cheaper).selected,'read2');
  assert.equal(audit([['a',0,0,1],['b',0,0,1]]).selected,'fixed');
  assert.equal(audit([['a',1,1,70],['b',0,0,50]]).selected,'fixed');
  const rows=proof([...cheaper,['c',0,0,500],['d',1,1,100,'read3']]);
  rows.find(t=>t.task==='d'&&t.arm==='fixed').tokens=5000;
  assert.equal(auditWholeTaskProof(rows,independentFamily).selected,'fixed');
});

function sample(task) {
  const rows=Array.from('ABABA',(key,i)=>({id:'E'+i,key,tool:'read',stdout:key,stderr:'',
    before:'sha256:x',after:'sha256:x',executed:true,complete:true,executionStatus:'native_tool_returned'}));
  const input=n=>({route:{id:'D1',progress_signal:'Find the source'},rows:rows.slice(0,n),window:12,
    actionsSinceReview:n,unresolvedAction:false});
  const branch=reward=>({input:input(5),outcome:{reward,tokens:100+reward,physical:1,roles:{[reward?'semantic_planner':'solver']:1}},
    coverage:{complete:true,decisions:4,monitorReviews:0,boundaryRevision:1,boundaryClock:5,sha256:'a'.repeat(64)},
    prefixes:[1,2,3,4].map(clock=>({revision:1,clock,policyId:'native',reason:'native_window',action:'continue',input:input(clock)}))});
  return {task,arms:{continue:branch(0),review:branch(1)}};
}
test('a successful fork can train read3 while read2 already diverged. Sealed promotion rechecks prefix reachability',t=>{
  const dir=mkdtempSync(path.join(tmpdir(),'delta-fork-v4-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  const script=fileURLToPath(new URL('../evolution/fork-selection.mjs',import.meta.url));
  function run(tasks) {
    execFileSync(process.execPath,[script,'--independent',dir],{input:JSON.stringify(tasks.map(sample))});
    return JSON.parse(readFileSync(path.join(dir,'selection.json')));
  }
  const single=run(['task-a']);
  assert.equal(single.selected,'fixed');
  assert.equal(single.scores.read2.paired,0);
  assert.equal(single.promotionAudit.unobserved.read2['task-a'].clock,4);
  assert.throws(()=>verifyPromotion(dir),/retains fixed/);
  const selection=run(['task-a','task-b']);
  assert.equal(selection.selected,'read3');
  assert.equal(verifyPromotion(dir),'read3');
  const records=JSON.parse(readFileSync(path.join(dir,'fork-development.json')));
  const assisted=structuredClone(records);
  assisted[0].sources.review.roles.monitor=1;
  assisted[0].sources.review.physical++;
  const screen=auditForkRecords(assisted,independentFamily);
  assert.equal(screen.promotionAudit.screened,'read3');
  assert.equal(screen.selected,'fixed');
  assert.equal(screen.promotionAudit.candidates.read3.eligible,false);
  records[0].prefixes.continue.steps.pop();
  assert.throws(()=>auditForkRecords(records,independentFamily),/Incomplete/);
  selection.selectedPolicy=independentPolicies.read2;
  delete selection.selectionId;
  selection.selectionId=createHash('sha256').update(JSON.stringify(selection)).digest('hex');
  writeFileSync(path.join(dir,'selection.json'),JSON.stringify(selection));
  assert.throws(()=>verifyPromotion(dir),/parameters changed/);
});

test('new development probes prefer unseen disagreements and cannot consume previous validation or post-divergence outcomes',()=>{
  function trial(task,group='legacyDiagnostic') {
    const at=point=>({point,reason,observed:'continue',action:'review'});
    return {task,group,points:9,defined:9,sha256:task,first:{read2:at(4),read3:at(5)}};
  }
  const trials=[trial('used'),trial('new'),trial('held','retrospectiveV2'),trial('failed','engineeringPrefix'),
    trial('prefer','previousMonitorOff'),trial('censored')];
  trials.at(-1).first.v2={point:3};
  const result=proposeForks(trials,['used'],audit([['a',0,1,120,'read3']]).promotionAudit);
  assert.deepEqual(result.primary.map(t=>[t.task,t.candidates]),[['prefer',['read3']],['new',['read3']]]);
  assert.equal(result.alternatives.length,2);
});
