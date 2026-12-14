import test from 'node:test';
import assert from 'node:assert/strict';
import {pendingWork} from '../src/completion-progress.mjs';

const launch='nohup build -o /tmp/out >/tmp/build.log 2>&1 </dev/null & echo $!';
const poll='tail -c 500 /tmp/build.log';
function add(s,command,stdout,fields={}) {
  const id='E'+(Object.keys(s.evidence).length+1);
  s.evidence[id]={id,tool:'bash',executed:true,complete:true,exitCode:0,command,stdout,...fields};
}
function fixture() {
  const s={evidence:{}};
  add(s,launch,'333');
  add(s,poll,'Progress: 25.0% ETA: 4m');
  return s;
}
test('detached progress spans actual observations and an empty artifact check',()=>{
  const s=fixture();
  assert.equal(pendingWork(s),null);
  add(s,poll,'Progress: 36%\nProgress: 41.5% ETA: 3m');
  add(s,'stat -c "%s %n" /tmp/out','0 /tmp/out');
  const result=pendingWork(s);
  assert.equal(result.evidenceId,'E3');
  assert.equal(result.percent,41.5);
  assert.equal(result.channel,'detached');
  assert.equal(pendingWork(structuredClone(s)),null);
  add(s,poll,'Progress: 61.5% ETA: 2m');
  assert.equal(pendingWork(s).percent,61.5);
  add(s,'check /tmp/out','candidate 1729 bytes');
  assert.equal(pendingWork(s),null);
});
test('one real plateau probe can bridge progress, duplicate replies and flat polls cannot',()=>{
  const s=fixture();
  add(s,poll,'Progress: 35%');
  assert.equal(pendingWork(s).grace,false);
  assert.equal(pendingWork(s),null);
  add(s,poll,'Progress: 35%');
  assert.equal(pendingWork(s).grace,true);
  add(s,poll,'Progress: 35%');
  assert.equal(pendingWork(s),null);
  add(s,poll,'Progress: 36%');
  assert.equal(pendingWork(s).grace,false);
  add(s,poll,'Progress: 30%');
  assert.equal(pendingWork(s),null);
});
test('terminal, unrelated, failed and unverifiable observations do not hold submission',()=>{
  for (const [cmd,out,extra] of [
    [poll,'Progress: 25%'], [poll,'Progress: 100%'], [poll,'Accuracy: 93%'],
    [poll,'Progress: 83%\nBuild completed'], [poll,'Progress: 83%\nJob failed'],
    [poll,'Progress: 94%\nCandidate bytes: 8888888'], [poll,'Progress: 77%\nOutput is ready'],
    [poll,'Progress: 83%\nKilled'], [poll,'Progress: 93%',{complete:false}],
    [poll,'Progress: 99%',{timedOut:true}], [poll,'Progress: 95%',{aborted:true}],
    [poll,'Progress: 90%',{taskSuccess:true}], [poll,'Progress: 92%',{checkStatus:'public_check_passed'}],
    [poll,'Progress: 89%',{exitCode:1}], [poll+'.old','Progress: 80%'],
    ['cat /project/readme.txt','Progress: 80%']
  ]) {
    const s=fixture();add(s,cmd,out,extra);
    assert.equal(pendingWork(s),null,cmd+' '+out);
  }
});
test('relaunching a log or stale progress never reuses old advancement',()=>{
  const s=fixture();
  add(s,poll,'Progress: 80%');
  add(s,launch,'666');
  add(s,poll,'Progress: 85%');
  assert.equal(pendingWork(s),null);
  add(s,poll,'Progress: 86%');
  add(s,'echo data','ok');
  add(s,'echo data','ok');
  assert.equal(pendingWork(s),null);
});
test('native observation requires a live registered producer and retires on final',()=>{
  const s={evidence:{}};
  const job={id:'a',status:'running'};
  const fields={jobId:'a',jobStage:'output',jobStatus:'running',complete:false,exitCode:null};
  add(s,'build','[ 5%]',fields);add(s,'build','[ 24%]',fields);
  assert.equal(pendingWork(s,[]),null);
  assert.equal(pendingWork(s,[{...job,status:'failed'}]),null);
  assert.equal(pendingWork(s,[job]).channel,'native');
  add(s,'build','[ 56%]',{...fields,jobStatus:'completed',jobStage:'final',complete:true,exitCode:0});
  assert.equal(pendingWork(s,[job]),null);
});
test('completed native polling of a separate detached producer keeps its own identity',()=>{
  const s=fixture();
  add(s,poll,'Progress: 90%',{jobId:'probe',jobStage:'final',jobStatus:'completed'});
  assert.equal(pendingWork(s).channel,'detached');
});
