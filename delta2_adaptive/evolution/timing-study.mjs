import {createHash} from 'node:crypto';
import {existsSync, mkdirSync, mkdtempSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {isDeepStrictEqual as equal} from 'node:util';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {isDatedSnapshot,read, requireValue, trial} from './timing-receipts.mjs';

const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const stamp = () => new Date().toISOString();
const policies = Object.fromEntries(Object.entries({early:2,fixed:3,late:5})
  .map(([arm,stallThreshold]) => [arm,{version:2,stallThreshold}]));

function publish(dir, name, value) {
  const records=path.join(dir,'records'), sealed=path.join(records,name), mirror=path.join(dir,name);
  mkdirSync(records,{recursive:true});
  const tmp=mkdtempSync(path.join(records,'.stage-'));
  try {
    if (!existsSync(sealed)) {
      const child=path.join(tmp,'sealed');mkdirSync(child);
      writeFileSync(path.join(child,'value'),JSON.stringify(value,null,2)+'\n');
      // Renaming a populated directory cannot replace another populated directory.
      try { renameSync(child,sealed); } catch(e) { if (!existsSync(sealed)) throw e; }
    }
    const actual=read(path.join(sealed,'value'));
    requireValue(equal(actual,value),'conflicting immutable study artifact: '+name);
    if (!existsSync(mirror)) {
      const file=path.join(tmp,'value');writeFileSync(file,JSON.stringify(actual,null,2)+'\n');
      renameSync(file,mirror);
    }
    requireValue(equal(read(mirror),actual),'altered study artifact: '+name);
    return actual;
  } finally { rmSync(tmp,{recursive:true,force:true}); }
}

function publicationTime(dir, name) {
  const record=path.join(dir,'records',name,'value');
  if (existsSync(record)) return read(record);
  try { return publish(dir,name,stamp()); }
  catch(error) { if (existsSync(record)) return read(record); throw error; }
}

function checkSplit(roster) {
  for (const [key,min] of [['development',2],['heldout',1],['previouslyExposed',0]]) {
    const group = key === 'previouslyExposed' ? (roster[key] ?? []) : roster[key];
    requireValue(Array.isArray(group) && group.length >= min && new Set(group).size === group.length &&
      group.every(s => typeof s === 'string' && /^[a-z0-9][a-z0-9_.-]*$/u.test(s)), 'invalid '+key+' task roster');
  }
  const excluded = new Set([...roster.development,...(roster.previouslyExposed ?? [])]);
  requireValue(roster.heldout.every(t => !excluded.has(t)), 'held-out task overlaps development or previous exposure');
}

const knownExposure = () => read(new URL('./diagnostic-exposure.json',import.meta.url));

export function initialize(dir, roster) {
  checkSplit(roster);
  const previouslyExposed=[...new Set([...knownExposure(),...(roster.previouslyExposed ?? [])])].sort();
  checkSplit({...roster,previouslyExposed});
  const study = {schema:1, created:publicationTime(dir,'registered-at.json'),
    development:roster.development,heldout:roster.heldout,previouslyExposed,
    sourceHash:workflowSourceIdentity().sourceHash,policies};
  study.studyId = hash(study);
  publish(dir,'study.json',study);
  for (const [arm,policy] of Object.entries(policies)) publish(dir,arm+'.json',policy);
  return study;
}

function loadStudy(dir) {
  const {studyId,...spec} = read(path.join(dir,'study.json'));
  checkSplit(spec);
  requireValue(knownExposure().every(t=>spec.previouslyExposed.includes(t)) &&
    studyId === hash(spec) && equal(spec.policies,policies) && spec.sourceHash === workflowSourceIdentity().sourceHash,
    'study lock or source changed');
  return {...spec,studyId};
}

function collect(tasks, arms, pathsFile, binding, sourceHash, earliestStart) {
  const paths = read(pathsFile), dir = path.dirname(path.resolve(pathsFile)), attempts = new Set(), results = [];
  requireValue(equal(Object.keys(paths).sort(),[...tasks].sort()), 'trial index does not match registered tasks');
  let config;
  for (const id of tasks) {
    const cells = paths[id];
    requireValue(cells && equal(Object.keys(cells).sort(),Object.keys(arms).sort()), 'missing or extra arm for '+id);
    let environment;
    for (const [arm,policy] of Object.entries(arms)) {
      const r = trial(path.resolve(dir,cells[arm]),id,policy,binding,sourceHash,earliestStart);
      config ??= r.config; environment ??= r.environment;
      requireValue(equal(r.config,config) && equal(r.environment,environment),'unmatched protocol, image, or task');
      requireValue(!attempts.has(r.attempt),'reused physical trial');
      attempts.add(r.attempt);
      results.push({arm,...r});
    }
  }
  return results;
}

function aggregate(rows, arm) {
  const trials = rows.filter(r => r.arm === arm);
  const versions = new Map();
  for (const trial of trials) for (const [key,count] of Object.entries(trial.observed)) {
    versions.set(key,(versions.get(key) ?? 0)+count);
  }
  const modelIdentities = [...versions].sort(([a],[b])=>a.localeCompare(b,'en')).map(([key,requests])=>{
    const [returnedModel,modelVersion,modelSnapshot,systemFingerprint] = JSON.parse(key);
    const specificVersionDisclosed = Boolean(modelVersion || modelSnapshot || isDatedSnapshot(trials[0].config.model,returnedModel));
    return {returnedModel,modelVersion,modelSnapshot,systemFingerprint,specificVersionDisclosed,requests};
  });
  return {passed:trials.reduce((s,r)=>s+r.score,0), tasks:trials.length,
    tokens:trials.reduce((s,r)=>s+r.tokens,0),physicalRequests:trials.reduce((s,r)=>s+r.requests,0),modelIdentities,
    routeConditionChanges:trials.filter(r=>r.executedDifferentlyFromLegacy>0).map(r=>({task:r.taskId,actions:r.executedDifferentlyFromLegacy}))};
}

function comparison(rows, candidate, control) {
  const prior = new Map(rows.filter(r => r.arm === control).map(r => [r.taskId,r]));
  const win = [], loss = [], changedTasks = [], commonPass = {tasks:0, candidateTokens:0, controlTokens:0};
  const changedOnWin = [];
  let changedTokenDelta = 0;
  for (const a of rows.filter(r => r.arm === candidate)) {
    const b = prior.get(a.taskId);
    if (a.score > b.score) win.push(a.taskId);
    if (a.score < b.score) loss.push(a.taskId);
    if (a.score && b.score) {
      commonPass.tasks++; commonPass.candidateTokens+=a.tokens; commonPass.controlTokens+=b.tokens;
    }
    const divergence = control === 'fixed' ? a.differentFromFixed : a.differentFromNative;
    if (divergence > 0) {
      changedTasks.push(a.taskId);
      changedTokenDelta += a.tokens - b.tokens;
      if (a.score > b.score) changedOnWin.push(a.taskId);
    }
  }
  const a = aggregate(rows,candidate), b = aggregate(rows,control);
  const supportedGain = (a.passed > b.passed && changedOnWin.length > 0) ||
    (a.passed === b.passed && a.tokens < b.tokens && changedTokenDelta < 0);
  return {win,loss,changedTasks,changedOnWin,changedTokenDelta,commonPass,supportedGain};
}

// Fixed wins exact ties. Ignore apparent development gains on which the
// threshold never changed a decision relative to the fixed control.
export function selectDevelopment(rows) {
  const summary = Object.fromEntries(Object.keys(policies).map(a=>[a,aggregate(rows,a)]));
  const contrasts = Object.fromEntries(['early','late'].map(a=>[a,comparison(rows,a,'fixed')]));
  const eligible = ['fixed',...['early','late'].filter(a=>contrasts[a].supportedGain)];
  eligible.sort((a,b) => summary[b].passed-summary[a].passed || summary[a].tokens-summary[b].tokens);
  return {selected:eligible[0],summary,contrasts};
}

export function fit(dir, pathsFile) {
  const s = loadStudy(dir);
  const rows = collect(s.development,policies,pathsFile,s.studyId,s.sourceHash,s.created);
  const ranking = selectDevelopment(rows);
  const result = {studyId:s.studyId,frozenAt:publicationTime(dir,'selected-at.json'),...ranking,rows};
  result.selectionId = hash(result);
  publish(dir,'selection.json',result);
  publish(dir,'adaptive.json',policies[ranking.selected]);
  return result;
}

// A diagnostic compares the two deployed arms on exposed development tasks.
// It records their outcomes separately from the three-threshold selection.
export function diagnose(dir, pathsFile) {
  const study = loadStudy(dir);
  const arms = {native:null, fixed:policies.fixed};
  const rows = collect(study.development,arms,pathsFile,study.studyId,study.sourceHash,study.created);
  const summary = Object.fromEntries(Object.keys(arms).map(arm=>[arm,aggregate(rows,arm)]));
  return publish(dir,'diagnostic-results.json',{studyId:study.studyId,mode:'diagnostic',summary,
    fixedVsNative:comparison(rows,'fixed','native'),rows});
}

export function evaluate(dir, pathsFile) {
  const s = loadStudy(dir);
  const {selectionId,...selection} = read(path.join(dir,'selection.json'));
  requireValue(selectionId === hash(selection) && selection.studyId === s.studyId &&
    equal(read(path.join(dir,'adaptive.json')),policies[selection.selected]),'selection changed after development');
  const arms = {native:null,fixed:policies.fixed,adaptive:policies[selection.selected]};
  const rows = collect(s.heldout,arms,pathsFile,selectionId,s.sourceHash,selection.frozenAt);
  requireValue(equal(rows[0].config,selection.rows[0].config),'held-out protocol differs from development');
  const summary = Object.fromEntries(Object.keys(arms).map(arm=>[arm,aggregate(rows,arm)]));
  const fixedVsNative = comparison(rows,'fixed','native'), adaptiveVsFixed = comparison(rows,'adaptive','fixed');
  const adaptiveVsNative = comparison(rows,'adaptive','native');
  const promoted = selection.selected !== 'fixed' && adaptiveVsFixed.supportedGain && adaptiveVsNative.supportedGain;
  const result = {studyId:s.studyId,selectionId,selected:selection.selected,promoted,
    summary,fixedVsNative,adaptiveVsFixed,adaptiveVsNative,rows};
  return publish(dir,'heldout-results.json',result);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const [op,a,b] = process.argv.slice(2);
  const commands = {init:(file,dir)=>initialize(dir,read(file)),diagnose,fit,evaluate};
  if (process.argv.length !== 5 || !Object.hasOwn(commands,op))
    throw Error('Use init roster.json studyDir | diagnose studyDir diagnostic-trials.json | fit studyDir development-trials.json | evaluate studyDir heldout-trials.json');
  const result = commands[op](a,b);
  console.log(JSON.stringify({studyId:result.studyId,selectionId:result.selectionId,selected:result.selected,promoted:result.promoted,summary:result.summary},null,2));
}
