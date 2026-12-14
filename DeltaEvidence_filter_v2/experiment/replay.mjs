import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {getEncoding} from 'js-tiktoken';
import * as old from '../../DeltaEvidence_filter/src/filter.mjs';
import * as oldLearning from '../../DeltaEvidence_filter/src/learning.mjs';
import {loadTraces} from '../../DeltaEvidence_filter/experiment/traces.mjs';
import {loadAdditional} from './additional.mjs';
import {anchors,labeledSteps} from '../src/demand.mjs';
import {delayedSteps} from './delayed.mjs';
import * as current from '../src/filter.mjs';
import * as learning from '../src/learning.mjs';
import {decodeFrame} from '../src/wire.mjs';
import {projectEvidenceIndex} from '../src/vendor/evidence-delivery.mjs';

const encoder=getEncoding('cl100k_base'), count=text=>encoder.encode(text,[],[]).length;
const sha=text=>createHash('sha256').update(text).digest('hex');
const hosts=['HLD','Recuris'], fold=current.makePolicy('fixed',Object.fromEntries(current.families.map(k=>[k,'fold'])),[]);
const arms=['delta','v1','wire','fold','own','swapped','pooled'];
const resultDir=new URL('../results/',import.meta.url);

function labels(run) {
  return {strict:labeledSteps(run.steps), broad:labeledSteps(run.steps,{includeSeen:true}), delayed:delayedSteps(run.steps)};
}
function score(run,demand,arm,policy) {
  const stats={tasks:1,receipts:0,steps:0,tokens:0,changed:0,
    strict:0,strictHits:0,strictLost:0,broad:0,broadHits:0,broadLost:0,delayed:0,delayedHits:0,delayedLost:0};
  let i=0, last=null, index=[];
  const v1=arm==='delta'||arm==='v1', digest=createHash('sha256');
  const filter=(v1?old:current).createFilter({host:run.host,taskId:run.taskId,policy,trial:true,allowTransfer:true,
    onView({context:{view},rendered}) {
      stats.receipts++;
      stats.changed+=Number(view.stdout!==rendered.stdout || view.stderr!==rendered.stderr);
      const shown=anchors(rendered.stdout+'\n'+rendered.stderr), fixed=anchors(view.stdout+'\n'+view.stderr);
      for (const [kind,maps] of Object.entries(demand)) {
        for (const word of maps[i].get(view.id)) {
          stats[kind]++;
          if (shown.has(word)) stats[kind+'Hits']++;
          else if (fixed.has(word)) stats[kind+'Lost']++;
        }
      }
      if (!v1) index.push(projectEvidenceIndex({evidence:[view]}).evidence[0]);
    }});
  for (const step of run.steps) {
    const text=filter.observe(step.receipts);
    if (!v1) {
      index=index.slice(-6);
      last=decodeFrame(text,last);
      assert.deepEqual(last.index,index);
      assert.deepEqual(last.additions.map(x=>x.id),step.receipts.map(r=>r.id));
    }
    stats.steps++;
    stats.tokens+=count(text);
    digest.update(String(Buffer.byteLength(text))+'\n'+text);
    i++;
  }
  return {...stats,outputSha256:digest.digest('hex')};
}

function learned(train) {
  const own={},v1={};
  for (const host of hosts) {
    own[host]=learning.fitProfiles(host,train.filter(p=>p.host===host).map(p=>p.cur));
    v1[host]=oldLearning.fitProfiles(host,train.filter(p=>p.host===host).map(p=>p.old));
  }
  const ids=[...new Set(train.map(p=>p.id))];
  const pooled=learning.fitProfiles('pooled',ids.map(id=>({
    host:'pooled',taskId:id,rows:train.filter(p=>p.id===id).flatMap(p=>p.cur.rows)
  })));
  return {own,v1,pooled};
}

async function main() {
  const dev=await loadTraces(), extra=await loadAdditional();
  const prev=JSON.parse(await readFile(new URL('../../DeltaEvidence_filter/results/replay.json',import.meta.url),'utf8'));
  const profiles=dev.runs.map(run=>({domain:run.benchmark,host:run.host,id:run.taskId,
    old:oldLearning.profileRun(run),cur:learning.profileRun(run,count)}));
  const folds=new Map(), totals={},rows=[],snapshots={};
  const devIds=new Set(dev.runs.map(r=>r.taskId));
  const cases=[...dev.runs.map(run=>({run,split:'development'})),...extra.runs.map(run=>({run,split:'new'}))];
  for (const {run,split} of cases) {
    const domain=run.trainingDomain??run.benchmark;
    const key=JSON.stringify([domain,split==='development'?run.taskId:null]);
    if (split==='new') assert(!devIds.has(run.taskId));
    if (!folds.has(key)) {
      folds.set(key,learned(profiles.filter(p=>p.domain===domain && p.id!==run.taskId)));
    }
    const model=folds.get(key),other=hosts.find(h=>h!==run.host);
    const policies={delta:null,v1:model.v1[run.host],wire:null,fold,own:model.own[run.host],swapped:model.own[other],pooled:model.pooled};
    const demand=labels(run), scores={}, cache=new Map();
    for (const arm of arms) {
      const policy=policies[arm],v1=arm==='delta'||arm==='v1';
      const signature=JSON.stringify([v1,current.families.map(k=>policy?.rules[k]??'full')]);
      if (!cache.has(signature)) cache.set(signature,score(run,demand,arm,policy));
      scores[arm]=cache.get(signature);
      if (policy) {assert(!policy.trainedOn.includes(run.taskId));snapshots[policy.id]=policy;}
    }
    if (split==='development') {
      const original=prev.rows.find(r=>r.dataset===run.benchmark&&r.host===run.host&&r.taskId===run.taskId);
      assert.equal(scores.delta.outputSha256,original.scores.delta.outputSha256);
      assert.equal(scores.v1.outputSha256,original.scores.own.outputSha256);
    }
    const name=[split,run.benchmark,run.host].join('/');
    const group=totals[name]??={};
    for (const arm of arms) {
      const summary=group[arm]??={};
      for (const [k,v] of Object.entries(scores[arm])) if (typeof v==='number') summary[k]=(summary[k]??0)+v;
    }
    rows.push({split,benchmark:run.benchmark,domain,host:run.host,id:run.taskId,sourceSha256:run.archiveSha256,
      policies:Object.fromEntries(Object.entries(policies).map(([k,p])=>[k,p?.id??null])),scores});
  }
  const candidates={};
  for (const domain of new Set(profiles.map(p=>p.domain))) {
    const full=learned(profiles.filter(p=>p.domain===domain));
    for (const host of hosts) candidates[domain+'-'+host]=full.own[host];
  }
  return {schema:2,tokenizer:'cl100k_base',protocol:sha(await readFile(new URL('./PROTOCOL.md',import.meta.url))),
    totals,rows,snapshots,candidates,provenance:[...dev.provenance,...extra.provenance]};
}

const report=await main(), data=JSON.stringify(report,null,2)+'\n', target=new URL('replay.json',resultDir);
if (process.argv.includes('--verify')) {
  assert.equal(sha(await readFile(target)),sha(data));
  console.log('Verified',report.rows.length,'runs',sha(data));
} else {
  await mkdir(resultDir,{recursive:true});
  await writeFile(target,data);
  for (const [id,policy] of Object.entries(report.candidates)) {
    await writeFile(new URL(id+'.candidate.json',resultDir),JSON.stringify(policy,null,2)+'\n');
  }
  for (const [id,group] of Object.entries(report.totals)) {
    console.log(id,...arms.map(k=>k+'='+[group[k].tokens,group[k].strictHits,group[k].broadHits,group[k].delayedHits].join('/')));
  }
}
