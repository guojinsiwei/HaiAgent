// Usage: node replay-scratch-slices.mjs <extracted-batch/jobs> [output.json]
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile,readdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import * as previous from '../../HLD_v7_iteration/src/diagnostic-feedback.mjs';
import * as candidate from '../src/diagnostic-feedback.mjs';

const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const [jobs,output]=process.argv.slice(2);
if(!jobs)throw Error('Supply the extracted batch jobs directory.');

function replay(events,implementation) {
  // The original arguments were logged with the receipt. Only the action
  // fields below are available to the gate; stream hashes enter at outcome.
  const actions=new Map();
  for(const e of events)if(e.event==='outcome' && e.evidence){
    const row=e.evidence;
    assert.equal(row.callId,e.callId);
    assert.ok(!actions.has(e.callId),'ambiguous callId '+e.callId);
    if(row.tool==='bash')assert.equal(typeof row.arguments?.command,'string');
    actions.set(e.callId,{name:row.tool,arguments:row.arguments??{},callId:e.callId});
  }
  const wouldQueue=[],wouldNudge=[];
  let active=null,routeChanges=0,matched=0,repeatedReceipts=0;
  const task={state:{observed:0},config:{workspace:'/app'},planner:{
    active:()=>active && {id:active},
    queue:(kind,receipts)=>{if(kind==='repeated_observation_loop')wouldQueue.push(receipts);}
  }};
  for(const e of events){
    if(e.event==='semantic_route_selected'||e.event==='semantic_route_switched'){
      if(active!==e.to)routeChanges++;
      active=e.to;
    }
    if(e.event==='semantic_route_action')assert.equal(e.route_id,active,'recorded route at dispatch');
    if(e.event==='gate' && e.decision.allowed){
      const call=actions.get(e.callId);
      if(call?.name!=='bash')continue;
      matched++;
      const hint=implementation.scratchFollowup(task,call,e.scope);
      if(hint){
        wouldNudge.push({callId:e.callId,time:e.time,commitSeq:e.commitSeq,activeRoute:active,
          currentEvidence:null,priorReceipts:hint.receipts});
        assert.equal(implementation.scratchFollowup(task,call,e.scope),null,'explicit rerun must pass the scratch guard');
      }
    }
    if(e.event==='outcome' && e.evidence){
      const row=structuredClone(e.evidence),call=actions.get(e.callId);
      if(row.semanticRoute)assert.equal(row.semanticRoute,active,'recorded route on receipt');
      if(!row.jobStage || row.jobStage==='final')task.state.observed++;
      const hint=wouldNudge.at(-1);
      if(hint?.callId===e.callId)hint.currentEvidence=row.id;
      delete row.repeatedScratchProbe;
      implementation.observeDiagnostics(task,call,row);
      if(row.repeatedScratchProbe)repeatedReceipts++;
    }
  }
  return {outcomes:actions.size,matchedBashGates:matched,routeChangesIncludingInitial:routeChanges,
    repeatedReceipts,wouldQueue,wouldNudge};
}

const rows=[];
for(const job of (await readdir(jobs)).filter(s=>/^tb2-iteration-hld-(?:new|old)-/u.test(s)).sort()){
  const trials=(await readdir(path.join(jobs,job))).filter(s=>s.includes('__'));
  assert.equal(trials.length,1,job);
  const directory=path.join(job,trials[0],'agent','live','kz');
  const files=(await readdir(path.join(jobs,directory))).filter(s=>s.endsWith('.jsonl'));
  assert.equal(files.length,1,directory);
  const source=path.join(directory,files[0]),bytes=await readFile(path.join(jobs,source));
  const events=bytes.toString('utf8').trimEnd().split(/\r?\n/u).map(line=>JSON.parse(line));
  for(let i=1;i<events.length;i++){
    const a=events[i-1],b=events[i];
    assert.ok(b.commitSeq>a.commitSeq || b.commitSeq===a.commitSeq && b.eventIndex>a.eventIndex,'journal sequence');
    assert.ok(Date.parse(b.time)>=Date.parse(a.time),'timestamp order');
    assert.equal(a.session,b.session);
  }
  const [,arm,task]=job.match(/^tb2-iteration-hld-(new|old)-(.+)$/u);
  rows.push({task,arm,source:source.split(path.sep).join('/'),sha256:sha(bytes),events:events.length,
    parent:replay(events,previous),repair:replay(events,candidate)});
}
const paired=new Map();
for(const row of rows)paired.set(row.task,[...(paired.get(row.task)??[]),row.arm]);
assert.equal(paired.size,10,'expected ten matched tasks');
for(const arms of paired.values())assert.deepEqual(arms.sort(),['new','old']);
const summary={batch:'tb2-hld-v7-iteration-paired10-4322b7a736c3-c631eb8533e1-quota-retry1',
  mode:'Fixed historical action stream; wouldQueue/wouldNudge are shadow decisions. No native tools or models ran. No score or token changes estimated.',
  parentModule:sha(await readFile(new URL('../../HLD_v7_iteration/src/diagnostic-feedback.mjs',import.meta.url))),
  repairModule:sha(await readFile(new URL('../src/diagnostic-feedback.mjs',import.meta.url))),rows};
const json=JSON.stringify(summary,null,2)+'\n';
if(output)await writeFile(output,json);
else process.stdout.write(json);
