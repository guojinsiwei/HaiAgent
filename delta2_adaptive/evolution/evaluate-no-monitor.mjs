import {createHash, randomUUID} from 'node:crypto';
import {readFileSync, readdirSync, writeFileSync, linkSync, unlinkSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {isDeepStrictEqual as equal} from 'node:util';
import {isDatedSnapshot, read, requireValue, trial} from './timing-receipts.mjs';
import {historyFamily,independentFamily,policiesFor} from './fork-selection.mjs';
import {verifyPromotion} from './verify-promotion.mjs';

const hash = value => createHash('sha256').update(value).digest('hex');
const arms = ['fixed','evolved'];

function totals(rows) {
  const versions = new Map(), roles = {};
  for (const row of rows) {
    for (const [id,n] of Object.entries(row.observed)) versions.set(id,(versions.get(id)??0)+n);
    for (const [name,usage] of Object.entries(row.roles)) {
      const role = roles[name] ??= {requests:0,tokens:0};
      role.requests+=usage.requests;
      role.tokens+=usage.tokens;
    }
  }
  const requestedModel = rows[0].config.model;
  const modelIdentities = [...versions].map(([id,requests])=>{
    const [returnedModel,version,snapshot,fingerprint] = JSON.parse(id);
    return {returnedModel,version,snapshot,fingerprint,requests,
      specificVersionDisclosed:Boolean(version || snapshot || isDatedSnapshot(requestedModel,returnedModel))};
  });
  return {attempts:rows.length,passed:rows.reduce((s,r)=>s+r.score,0),tokens:rows.reduce((s,r)=>s+r.tokens,0),
    requests:rows.reduce((s,r)=>s+r.requests,0),roles,requestedModel,modelIdentities,
    modelIDUndisclosedRequests:modelIdentities.filter(id=>!id.returnedModel).reduce((s,id)=>s+id.requests,0),
    specificVersionUndisclosedRequests:modelIdentities.filter(id=>!id.specificVersionDisclosed).reduce((s,id)=>s+id.requests,0)};
}

export function evaluateNoMonitor(directory) {
  const root=path.resolve(directory);
  const readAt=name=>read(path.join(root,name));
  const plan=readAt('timing-plan.json'), proto=readAt('protocol.json');
  const {studyId,...study}=readAt('paired-study.json');
  const selection=readAt('selection.json');
  const {selectionId,...selectedBody}=selection;
  const seals=readAt('ready.json').files;
  for (const file of ['paired-study.json','selection.json','timing-plan.json','protocol.json','claimed-pending.json'])
    requireValue(hash(readFileSync(path.join(root,file)))===seals[file],'changed sealed file '+file);
  requireValue(hash(JSON.stringify(study))===studyId && studyId===plan.validation &&
    hash(JSON.stringify(selectedBody))===selectionId &&
    hash(readFileSync(path.join(root,'selection.json')))===study.selectionSha256,'changed study or selection');
  if (study.developmentStudy===selectionId) {
    const modules=Object.keys(selection.sourceHashes).filter(key=>key.startsWith('src/')).sort()
      .map(key=>[key.slice(4),selection.sourceHashes[key]]);
    requireValue(modules.length>0 && hash(JSON.stringify(modules))===study.sourceHash &&
      selection.developmentTasks.every(t=>study.excluded.includes(t)),'fork selection source or split mismatch');
  } else {
    requireValue(selection.studyId===study.developmentStudy && selection.sourceHash===study.sourceHash &&
      equal(study.tasks,selection.heldout),'whole-task selection source or split mismatch');
  }
  const evolved=plan.policies.evolved;
  const history=evolved.version===5, independent=history || evolved.version===4;
  if (independent) {
    requireValue(selection.schema===(history?4:3) && selection.policyFamily===(history?historyFamily:independentFamily) &&
      ((!history && !Object.hasOwn(study,'policyFamily')) || study.policyFamily===selection.policyFamily) &&
      equal(policiesFor(selection.policyFamily)[selection.selected],evolved),'unexpected independent timing intervention');
    if (history) {
      requireValue(study.developmentStudy===selection.studyId && selectionId!==study.developmentStudy &&
        selection.developmentTasks.every(t=>study.excluded.includes(t)),'history split changed');
      verifyPromotion(root);
    }
  } else {
    requireValue(evolved.version===3 && selection.schema!==3 && !Object.hasOwn(study,'policyFamily'),
      'unexpected legacy timing policy');
  }
  requireValue(plan.mode==='evolved-no-monitor' && proto.monitorEnabled===false && equal(plan,proto.timing) &&
    equal(plan.tasks,study.tasks) && plan.tasks.length>0 && new Set(plan.tasks).size===plan.tasks.length &&
    plan.tasks.every(t=>!study.excluded.includes(t) && !selection.developmentTasks.includes(t)) &&
    plan.sourceHash===study.sourceHash && selection.decision==='promote' &&
    equal(Object.keys(plan.policies).sort(),['evolved','fixed']) &&
    equal(plan.policies.fixed,{version:2,stallThreshold:3}) &&
    equal(selection.selectedPolicy,plan.policies.evolved),'unexpected arms, held-out roster, or selection');
  const jobs=readAt('admissions.json').rows, registered=readAt('claimed-pending.json').rows, pairs=[], attempts=new Set();
  requireValue(jobs.length===2*plan.tasks.length,'incomplete or duplicate admitted cells');
  requireValue(equal(jobs.map(j=>[j.job,j.arm,j.task]).sort(),registered.map(j=>[j.job,j.arm,j.task]).sort()),
    'admitted jobs differ from registered roster');
  let sharedConfig;
  for (const task of plan.tasks) {
    const pair={task};
    let environment;
    for (const arm of arms) {
      const matches=jobs.filter(j=>j.task===task && j.arm===arm);
      requireValue(matches.length===1 && path.basename(matches[0].job)===matches[0].job,'expected one registered job per arm and task');
      const job=path.join(root,'jobs',matches[0].job);
      const trials=readdirSync(job,{withFileTypes:true}).filter(e=>e.isDirectory());
      requireValue(trials.length===1,'expected one fresh execution per cell');
      const dir=path.join(job,trials[0].name);
      const r=trial(dir,task,plan.policies[arm],studyId,plan.sourceHash,study.createdAt);
      if (history && arm==='evolved')
        requireValue(r.historyResponses<=(r.roles.semantic_planner?.requests??0),'Missing billed history planner response');
      const pin=read(path.join(dir,'agent/live/monitor-ablation.json'));
      requireValue(pin.task===task && pin.validation===studyId && pin.arm==='monitor-off' && pin.trialArm===arm &&
        pin.monitorEnabled===false && pin.plannerEnabled===true && pin.criticEnabled===true &&
        equal(pin.policy,plan.policies[arm]) && !r.roles.monitor,'wrong effective arm or unexpected physical Monitor call');
      sharedConfig ??=r.config;
      environment ??=r.environment;
      requireValue(equal(sharedConfig,r.config) && equal(environment,r.environment) && !attempts.has(r.attempt),
        'inconsistent config, official task, image or repeated attempt');
      attempts.add(r.attempt);
      pair[arm]=r;
    }
    pairs.push(pair);
  }
  const summary=Object.fromEntries(arms.map(arm=>[arm,totals(pairs.map(p=>p[arm]))]));
  const common=pairs.filter(p=>p.fixed.score===1&&p.evolved.score===1);
  const jointlyPassed={tasks:common.map(p=>p.task),...Object.fromEntries(arms.map(arm=>[arm,common.reduce((n,p)=>n+p[arm].tokens,0)]))};
  return {studyId,selectionId:selection.selectionId,selected:plan.policies.evolved,sourceHash:plan.sourceHash,
    ...(independent && {policyFamily:selection.policyFamily,intervention:selection.selected}),
    protocol:sharedConfig,summary,jointlyPassed,tokenDelta:summary.evolved.tokens-summary.fixed.tokens,
    jointlyPassedTokenDelta:jointlyPassed.evolved-jointlyPassed.fixed,
    gains:pairs.filter(p=>p.evolved.score>p.fixed.score).map(p=>p.task),
    losses:pairs.filter(p=>p.evolved.score<p.fixed.score).map(p=>p.task),
    exercised:pairs.filter(p=>p.evolved.differentFromFixed>0).map(p=>p.task),
    pairs:pairs.map(p=>({task:p.task,...Object.fromEntries(arms.map(arm=>{
      const r=p[arm];
      return [arm,{trial:r.trial,score:r.score,tokens:r.tokens,requests:r.requests,roles:r.roles,
        decisions:r.decisions,executedDifferences:r.differentFromFixed,firstExecutedFixedDivergence:r.firstExecutedFixedDivergence??null,
        ...(history && {divergencesFromFixed:r.divergencesFromFixed}),
        ...(history && arm==='evolved' && {historyResponses:r.historyResponses,historySwitches:r.historySwitches,
          historyFollowups:r.historyFollowups}),
        ...(independent && {executedReasons:r.executedReasons??[]}),modelIdentities:r.observed}];
    }))}))};
}

if (process.argv[1] && import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) {
  requireValue(process.argv.length===4,'Usage: evaluate-no-monitor.mjs HELDOUT_CAMPAIGN OUTPUT_JSON');
  const report=evaluateNoMonitor(process.argv[2]), dst=path.resolve(process.argv[3]);
  const tmp=dst+'.'+randomUUID()+'.tmp';
  writeFileSync(tmp,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  try { linkSync(tmp,dst); }
  catch (error) { if (error.code!=='EEXIST' || readFileSync(tmp,'utf8')!==readFileSync(dst,'utf8')) throw error; }
  finally { unlinkSync(tmp); }
  console.log(JSON.stringify({tasks:report.pairs.length,summary:report.summary,exercised:report.exercised}));
}
