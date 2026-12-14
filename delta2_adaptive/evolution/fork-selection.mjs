import {createHash} from 'node:crypto';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {parseReviewPolicy, reviewTimingDecision, routeReviewPolicy} from '../src/review-timing.mjs';
import {deepStrictEqual} from 'node:assert';

export const policies = {
  fixed:{version:2,stallThreshold:3},
  early:{version:3,stallThreshold:3,blockedReviewAfter:4},
  late:{version:3,stallThreshold:3,blockedReviewAfter:8}
};
export const independentFamily = 'independent-v4';
const change = (readRepeats,failedChecks) => parseReviewPolicy({version:4,stallThreshold:3,readRepeats,failedChecks});
export const independentPolicies = Object.freeze({
  fixed:routeReviewPolicy, read2:change(2,0), read3:change(3,0), check2:change(0,2)
});
const independentTriggers = {read2:'repeated_route_reads',read3:'repeated_route_reads',check2:'repeated_failed_check'};
export const historyFamily = 'history-v5';
const history = historyRepeats => parseReviewPolicy({version:5,stallThreshold:3,historyRepeats});
export const historyPolicies = Object.freeze({fixed:routeReviewPolicy,history3:history(3),history5:history(5)});
const historyTriggers = {history3:'repeated_history_reads',history5:'repeated_history_reads'};
export function policiesFor(family) {
  if (family===undefined) return policies;
  if (family===independentFamily) return independentPolicies;
  if (family===historyFamily) return historyPolicies;
  throw Error('Unknown timing family');
}
const hash = data => createHash('sha256').update(data).digest('hex');
const identifier = data => hash(JSON.stringify(data));
const write = (file,data) => fs.writeFileSync(file,JSON.stringify(data,null,2)+'\n');

// Both interventions ship together in the v3 runtime. A whole-task outcome
// that encountered both cannot establish a benefit for either individually.
const enabledTriggers = ['blocked_operation','repeated_route_reads'];

function auditTrigger(cells, name, trigger, independent=false) {
  const isolated = cells.filter(cell => {
    const reasons=cell[name].executedReasons;
    return reasons.length===1 && reasons[0]===trigger;
  });
  const gains=isolated.reduce((n,cell)=>n+cell[name].reward-cell.fixed.reward,0);
  // Spending less on two failures is not evidence of better exploration.
  const saving=cell=>(!independent || (cell.fixed.reward && cell[name].reward)) ? cell.fixed.tokens-cell[name].tokens : 0;
  const savings=isolated.reduce((n,cell)=>n+saving(cell),0);
  const netTokens=isolated.reduce((n,c)=>n+c.fixed.tokens-c[name].tokens,0);
  const unsupportedAfterOmitting=isolated.filter(cell=>{
    const otherGains=gains-(cell[name].reward-cell.fixed.reward);
    const otherSavings=savings-saving(cell);
    const otherNet=netTokens-(cell.fixed.tokens-cell[name].tokens);
    return otherGains<0 || (otherGains===0 && (otherSavings<=0 || otherNet<=0));
  }).map(cell=>cell.task);
  return {isolatedTasks:isolated.map(cell=>cell.task),gains,savings,...(independent&&{netTokens}),unsupportedAfterOmitting,
    supported:isolated.length>=2 && unsupportedAfterOmitting.length===0 &&
      (!independent || gains>0 || (netTokens>0 && savings>0))};
}

export function choose(cells, family, missing=new Map()) {
  const names=Object.keys(policiesFor(family));
  const single=family!==undefined, historyOnly=family===historyFamily;
  if (historyOnly && missing.size) throw Error('History selection requires complete whole-task trials');
  const reasons=historyOnly?historyTriggers:independentTriggers;
  if (!cells.length || new Set(cells.map(cell=>cell.task)).size!==cells.length)
    throw Error('Expected distinct development tasks');
  for (const cell of cells) {
    if (typeof cell.task!=='string' || !cell.task) throw Error('Missing development task identity');
    for (const name of names) {
      if (missing.get(name)?.has(cell.task)) continue;
      const row=cell[name];
      if (!row || ![0,1].includes(row.reward) || !Number.isSafeInteger(row.tokens) || row.tokens<=0 ||
          !Array.isArray(row.executedReasons) || new Set(row.executedReasons).size!==row.executedReasons.length ||
          row.executedReasons.some(reason=>single ? reason!==reasons[name] : !enabledTriggers.includes(reason)) ||
          (name==='fixed' && row.executedReasons.length))
        throw Error('Invalid outcome or undeclared timing intervention: '+cell.task+'/'+name);
    }
  }
  const matched=name=>cells.filter(cell=>!missing.get(name)?.has(cell.task));
  const scores=Object.fromEntries(names.map(name=>{
    const rows=matched(name);
    const passed=rows.filter(cell=>cell[name].reward===1).length;
    const tokens=rows.reduce((sum,cell)=>sum+cell[name].tokens,0);
    const gains=rows.filter(cell=>cell[name].reward>cell.fixed.reward).length;
    const losses=rows.filter(cell=>cell[name].reward<cell.fixed.reward).length;
    const cheaper=rows.filter(cell=>cell[name].tokens<cell.fixed.tokens).length;
    return [name,{passed,tokens,gains,losses,cheaper,...(single && {paired:rows.length,
      pairedFixedPassed:passed-gains+losses,pairedFixedTokens:rows.reduce((sum,c)=>sum+c.fixed.tokens,0)})}];
  }));
  const candidates={};
  for (const name of names.filter(n=>n!=='fixed')) {
    const required=single?[reasons[name]]:enabledTriggers;
    const triggers=Object.fromEntries(required.map(t=>[t,auditTrigger(matched(name),name,t,single)]));
    const gains=single?triggers[required[0]].gains:scores[name].gains;
    const globalBenefit=scores[name].losses===0 && (gains>0 || scores[name].tokens<(scores[name].pairedFixedTokens??scores.fixed.tokens));
    candidates[name]={eligible:globalBenefit && Object.values(triggers).every(t=>t.supported),globalBenefit,triggers};
  }
  const eligible=names.filter(name=>name==='fixed'||candidates[name].eligible);
  if (single) {
    // Compare incremental benefit only on tasks where the change actually ran.
    // Prefer the later read threshold when the observations cannot distinguish them.
    const effect=name=>candidates[name]?.triggers[reasons[name]]??{gains:0,netTokens:0,savings:0};
    const tie=historyOnly?['fixed','history5','history3']:['fixed','read3','read2','check2'];
    eligible.sort((a,b)=>effect(b).gains-effect(a).gains || effect(b).netTokens-effect(a).netTokens || effect(b).savings-effect(a).savings ||
      tie.indexOf(a)-tie.indexOf(b));
    const rule=historyOnly?'whole-task-history-v5':'one-change-first-divergence-v4';
    return {selected:eligible[0],scores,promotionAudit:{rule,candidates,
      unobserved:Object.fromEntries([...missing].map(([arm,byTask])=>[arm,Object.fromEntries(byTask)]))}};
  }
  eligible.sort((a,b)=>scores[b].passed-scores[a].passed || scores[a].tokens-scores[b].tokens ||
    ['fixed','late','early'].indexOf(a)-['fixed','late','early'].indexOf(b));
  return {selected:eligible[0],scores,promotionAudit:{rule:'per-trigger-leave-one-task-out-v1',enabledTriggers,candidates}};
}

function decisionsFor(input, arms) {
  return Object.fromEntries(Object.entries(arms).map(([name,policy])=>{
    const {action,reason}=reviewTimingDecision({...input,policy});
    return [name,{action,reason}];
  }));
}

// A historical decision is useful only if the policy could still have reached
// it. Store decisions and identifiers, never the commands, file contents or
// downstream task score in the policy input.
export function summarizePrefix({coverage,prefixes}) {
  const steps=prefixes.map(({input,revision,clock,action,reason,policyId})=>{
    const {route,window,actionsSinceReview,unresolvedAction,rows}=input;
    return {revision,clock,route:route.id,window,actionsSinceReview,unresolvedAction,
      receipts:rows.map(r=>r.id),policyId,action,reason,choices:decisionsFor(input,independentPolicies)};
  });
  return {coverage,steps};
}

function earlierDivergences(record,names) {
  const earlier={};
  const {continue:left,review:right}=record.prefixes;
  for (const {coverage,steps} of [left,right]) {
    if (coverage.complete!==true || coverage.decisions!==steps.length || !/^[a-f0-9]{64}$/u.test(coverage.sha256))
      throw Error('Incomplete fork history: '+record.task);
  }
  const keys=({choices,...step})=>step;
  deepStrictEqual(left.steps.map(keys),right.steps.map(keys),'Different timing histories: '+record.task);
  for (const field of ['boundaryRevision','boundaryClock'])
    deepStrictEqual(left.coverage[field],right.coverage[field],'Unmatched fork boundary');
  for (const {steps} of [left,right]) {
    for (const step of steps) {
      const action=step.actionsSinceReview>=step.window?'review':'continue';
      if (step.policyId!=='native' || step.action!==action || step.reason!=='native_window')
        throw Error('Unverified history at '+record.task);
      for (const name of names) {
        const choice=step.choices[name];
        if (!['review','continue'].includes(choice.action)) throw Error('Invalid prefix decision');
        if (choice.action!==action && !earlier[name]) earlier[name]={arm:name,revision:step.revision,
          clock:step.clock,route:step.route,last:step.receipts.at(-1)??null,action:choice.action,reason:choice.reason};
      }
    }
  }
  return earlier;
}

export function auditForkRecords(records, family) {
  if (family===historyFamily) throw Error('History selection requires whole-task trials');
  if (new Set(records.map(r=>r.task)).size!==records.length) throw Error('Repeated development task');
  const single=family===independentFamily;
  const names=Object.keys(single?independentPolicies:policies);
  const missing=new Map();
  const monitorExposure=[];
  const cells=records.filter(r=>!r.excluded).map(r=>{
    const cell={task:r.task};
    const unreachable=single?earlierDivergences(r,names):{};
    if (single && ['continue','review'].some(arm=>{
      const {roles,physical}=r.sources[arm];
      return r.prefixes[arm].coverage.monitorReviews!==0 || !roles || roles.monitor ||
        !(physical>0) || Object.values(roles).reduce((n,v)=>n+v,0)!==physical;
    })) monitorExposure.push(r.task);
    for (const name of names) {
      if (unreachable.fixed || unreachable[name]) {
        if (!missing.has(name)) missing.set(name,new Map());
        missing.get(name).set(r.task,unreachable.fixed??unreachable[name]);
        continue;
      }
      const choice=r.decisions.continue[name],other=r.decisions.review[name];
      if (!['continue','review'].includes(choice.action) || choice.action!==other.action ||
          choice.reason!==other.reason) throw Error('Unmatched fork policy decision: '+r.task);
      const outcome=r.sources[choice.action];
      const changed=choice.action!==r.decisions.continue.fixed.action;
      if (single && changed && choice.action!=='review') throw Error('Unexpected deferral at fork');
      cell[name]={reward:outcome.reward,tokens:outcome.tokens,executedReasons:changed?[choice.reason]:[]};
    }
    return cell;
  });
  const result=choose(cells,family,missing);
  // Monitor-assisted continuations can prioritize a new fork. They cannot
  // substitute for a measured development comparison with Monitor disabled.
  if (monitorExposure.length) {
    const audit=result.promotionAudit;
    audit.monitorOrUnknown=monitorExposure;
    audit.screened=result.selected;
    for (const candidate of Object.values(audit.candidates)) candidate.eligible=false;
    result.selected='fixed';
  }
  return result;
}

export function auditWholeTaskProof(proof, family) {
  const arms=policiesFor(family);
  const tasks=new Map();
  for (const row of proof) {
    if (!Object.hasOwn(arms,row.arm) || !Array.isArray(row.executedReasons) ||
        !Number.isSafeInteger(row.executedChanges) || row.executedChanges<row.executedReasons.length ||
        (row.executedChanges===0)!==(row.executedReasons.length===0))
      throw Error('Incomplete whole-task intervention receipt');
    if (family===historyFamily && row.executedChanges>0) {
      const first=row.firstExecutedFixedDivergence;
      if (first?.confirmation!=='planner_response_completed' || first.reason!==historyTriggers[row.arm] ||
          first.action!=='review' || first.fixedAction!=='continue' || row.executedReasons[0]!==first.reason)
        throw Error('Missing completed history review');
    }
    if (!tasks.has(row.task)) tasks.set(row.task,{task:row.task});
    const cell=tasks.get(row.task);
    if (cell[row.arm]) throw Error('Repeated development arm on '+row.task);
    cell[row.arm]=row;
  }
  return choose([...tasks.values()],family);
}

// Re-evaluate an archived set of decisions without replaying or relabeling any
// run. The new read-only audit has a separate path from the historical winner.
function auditArchive(dir, output) {
  const evidence=fs.readFileSync(path.join(dir,'fork-development.json'));
  const records=JSON.parse(evidence);
  const {selectionId,...previous}=JSON.parse(fs.readFileSync(path.join(dir,'selection.json')));
  if (identifier(previous)!==selectionId || previous.dataSha256!==hash(evidence) ||
      previous.outcomeSha256!==identifier(records.map(r=>[r.task,r.sources??null])) ||
      identifier(previous.developmentTasks)!==identifier(records.map(r=>r.task)))
    throw Error('Archived decision records differ from their selection seal');
  const result=auditForkRecords(records);
  const summary={schema:2,scope:previous.scope,previousSelectionId:selectionId,
    developmentTasks:previous.developmentTasks,validDevelopmentTasks:records.filter(r=>!r.excluded).map(r=>r.task),
    dataSha256:previous.dataSha256,outcomeSha256:previous.outcomeSha256,
    selectorSha256:hash(fs.readFileSync(fileURLToPath(import.meta.url))),
    ...result,selectedPolicy:policies[result.selected],decision:result.selected==='fixed'?'keep-fixed':'promote'};
  summary.auditId=identifier(summary);
  fs.writeFileSync(output,JSON.stringify(summary,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({decision:summary.decision,selected:summary.selected,auditId:summary.auditId}));
}

function main() {
  if (process.argv[2]==='--audit-archive') {
    if (process.argv.length!==5) throw Error('Expected --audit-archive ARCHIVE_DIRECTORY NEW_AUDIT_FILE');
    return auditArchive(process.argv[3],process.argv[4]);
  }
  const single=process.argv[2]==='--independent';
  const family=single?independentFamily:undefined;
  const arms=single?independentPolicies:policies;
  const dir=process.argv[single?3:2];
  const samples=JSON.parse(fs.readFileSync(0,'utf8'));
  const records=[];
  for(const s of samples) {
    if(s.excluded){records.push(s);continue;}
    const decisions={},prefixes={};
    const sources={};
    for (const [arm,branch] of Object.entries(s.arms)) {
      decisions[arm]=decisionsFor(branch.input,arms);
      if (single) prefixes[arm]=summarizePrefix(branch);
      sources[arm]={inputSha256:identifier(branch.input),...branch.outcome};
    }
    // Scope and action-key hashes already match at the fork. Also require
    // both reconstructed branches to agree on every candidate's action.
    if(Object.keys(arms).some(n=>decisions.continue[n].action!==decisions.review[n].action))
      throw Error('Branch timing features disagree at '+s.task);
    records.push({task:s.task,root:s.root,pairSha256:s.pairSha256,decisions,sources,...(single&&{prefixes})});
  }
  const {selected,scores,promotionAudit}=auditForkRecords(records,family);
  fs.mkdirSync(dir,{recursive:true});
  const evidence=path.join(dir,'fork-development.json');
  write(evidence,records);
  const project=fileURLToPath(new URL('../',import.meta.url));
  const sourceHashes={};
  for (const f of ['evolution/fork-inputs.py','evolution/fork-selection.mjs',
    ...fs.readdirSync(path.join(project,'src')).filter(n=>n.endsWith('.mjs')).sort().map(n=>'src/'+n)])
    sourceHashes[f]=hash(fs.readFileSync(path.join(project,f)));
  const summary={schema:single?3:2,...(single&&{policyFamily:family}),
    scope:'Local action comparison at historical matched fork states. Monitor setting follows archived continuation.',
    developmentTasks:samples.map(s=>s.task),validDevelopmentTasks:records.filter(s=>!s.excluded).map(s=>s.task),
    baselinePolicy:arms.fixed,selectedPolicy:arms[selected],decision:selected==='fixed'?'keep-fixed':'promote',
    selected,scores,promotionAudit,changedTasks:records.filter(s=>!s.excluded&&!promotionAudit.unobserved?.[selected]?.[s.task]&&s.decisions.continue[selected].action!==s.decisions.continue.fixed.action).map(s=>s.task),
    dataSha256:hash(fs.readFileSync(evidence)),outcomeSha256:identifier(records.map(r=>[r.task,r.sources??null])),sourceHashes};
  summary.selectionId=identifier(summary);
  write(path.join(dir,'selection.json'),summary);
  console.log(JSON.stringify({selected,scores,changedTasks:summary.changedTasks,selectionId:summary.selectionId}));
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main();
