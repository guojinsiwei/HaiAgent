// An offline proxy for detecting archive loops. Never use these labels as
// evidence that a Planner call would improve the verdict or reduce usage.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {configuration,digest} from '../src/policy.mjs';
import {parsePolicy,seedPolicy} from '../src/evolved-policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {applyEvolution} from '../src/harness-step.mjs';
import {propose} from '../evolution/induce.mjs';

const archiveFile=new URL('../../experiment_records/tb2-delta2-history-v5-20261213/checked-history.json',import.meta.url);
const archiveSha256='84ced23c575a45ec63656e979c14dca631ca4ee5efc1323c234e842d9064f378';
const provenance={source:'retrospective-next-read',proposalOnly:true,promotable:false,archiveSha256};

function loadTraces() {
  const data=readFileSync(archiveFile);
  assert.equal(createHash('sha256').update(data).digest('hex'),archiveSha256,'unexpected diagnostic corpus');
  const traces=JSON.parse(data).map(({task,arm,journal,steps})=>({task,arm,journal,steps}));
  assert.equal(new Set(traces.map(t=>t.journal)).size,17);
  assert.equal(new Set(traces.map(t=>t.task)).size,9);
  return traces;
}

// The generator consumes only the observed prefix. The policy sees aggregate
// fields, never the task name, command, stored page, score or a future turn.
export function* opportunities(steps,policy=seedPolicy()) {
  let planner, segment=0;
  for (const [index,step] of steps.entries()) {
    const {revision,pending,clock,lastClock,actions,window,beforeNextTurn,unresolved,...page}=step;
    if (!revision || pending) {planner=null;continue;}
    if (planner?.state.revision!==revision) {
      planner=new SemanticPlanner(configuration({monitorEnabled:false,semanticPlannerEnabled:true,
        semanticRouteWindow:window,reviewTimingPolicy:policy}));
      Object.assign(planner.state,{phase:'solving',revision,active:'D1',timing:{receipts:[]},
        routes:[{id:'D1',status:'active',reviewed_at:0}]});
    }
    planner.active().executions=actions;
    planner.state.lastAttemptClock=lastClock;
    planner.observeHistory(page);
    const pages=planner.state.timing.pages;
    if (pages.length===1) segment++;
    if (!beforeNextTurn || unresolved) continue;
    applyEvolution(planner,{clock,scope:page.scope,tools:page.tools});
    const event=planner.drain().find(e=>e.event==='harness_decision');
    if (!event) continue;
    const {action,ruleIndex,features}=event;
    assert.equal(planner.due(clock),action!=='continue');
    yield {index,segment,pages,features,action,ruleIndex};
    if (action!=='continue') return;
  }
}

// The next archived page may be many tool calls away. A gap terminates a loop.
// Missing trailing observations cannot establish a negative example.
function nextRead(steps,{index,pages}) {
  const now=steps[index], next=steps[index+1];
  if (!next || next.request<=now.request) return null;
  if (next.tools!==now.tools+1) return false;
  if (!next.scope || next.pending || next.unresolved || next.revision!==now.revision) return null;
  return next.scope===now.scope && pages.some(p=>p.id===next.id && p.offset===next.offset &&
    p.chars===next.chars && p.hash===next.hash);
}

// A single uninterrupted run of page reads can cause at most one extra
// Planner call. Pick its first eligible prefix before inspecting future reads.
// Keep the overlapping all-prefix variant as a sensitivity check.
export function examples({task,steps},{allPrefixes=false}={}) {
  const rows=[];
  let last;
  for (const point of opportunities(steps)) {
    if (!allPrefixes && point.segment===last) continue;
    last=point.segment;
    const label=nextRead(steps,point);
    if (label!==null) rows.push({task,features:point.features,preferred:label?'contrast':'continue'});
  }
  return rows;
}

// Cold-start proposals only. Scored promotion must come from separate trials.
export function loadWeakFeedback() {
  const traces=loadTraces();
  return {...provenance,tasks:[...new Set(traces.map(t=>t.task))],samples:traces.flatMap(t=>examples(t))};
}

export function firstIntervention(policy,steps) {
  let eligible=0,continuedBeforeAnotherRepeat=false;
  for (const point of opportunities(steps,policy)) {
    eligible++;
    const repeated=nextRead(steps,point);
    if (point.action!=='continue') {
      return {eligible,tool:steps[point.index].tools,features:point.features,action:point.action,ruleIndex:point.ruleIndex,
        nextReadRepeated:repeated,outcome:repeated===null?'unknown':repeated?'repeatAhead':'noRepeatAhead'};
    }
    if (repeated===true) continuedBeforeAnotherRepeat=true;
  }
  return {eligible,action:'continue',outcome:!eligible?'ineligible':
    continuedBeforeAnotherRepeat?'missedRepeat':'noIntervention'};
}

// The order is fixed by first appearance in the source, independent of labels.
// Each fold restarts from the empty rule set. The learner normalizes by task.
function learn(training,byTask) {
  let parent=seedPolicy();
  const rounds=[],feedback=[];
  for(let i=0;i<training.length;i+=2) {
    const batch=training.slice(i,i+2);
    const fresh=batch.flatMap(task=>byTask.get(task));
    feedback.push(...fresh);
    const {policy:child,edits}=fresh.length ? propose(parent,feedback) : {policy:parent,edits:[]};
    rounds.push({batch,added:fresh.length,cumulative:feedback.length,parent:digest(parent),
      candidate:digest(child),changed:digest(parent)!==digest(child),edits});
    parent=child;
  }
  return {policy:parent,rounds};
}

function counts(results) {
  const out={traces:results.length,interventions:0,repeatAhead:0,noRepeatAhead:0,unknown:0,
    ineligible:0,missedRepeat:0,noIntervention:0};
  for (const result of results) {
    out[result.outcome]++;
    if (result.action!=='continue') out.interventions++;
  }
  return out;
}

function crossValidate(traces,tasks,options) {
  const byTask=new Map(tasks.map(task=>[task,
    traces.filter(t=>t.task===task).flatMap(t=>examples(t,options))]));
  const folds=tasks.map(task=>{
    const training=tasks.filter(t=>t!==task);
    const {policy,rounds}=learn(training,byTask);
    const results=traces.filter(t=>t.task===task).map(({arm,journal,steps})=>({
      arm,journal,...firstIntervention(policy,steps)
    }));
    return {heldOut:task,rounds,proposedRules:policy.rules,results};
  });
  const samples=[...byTask.values()].flat();
  return {
    weakLabels:{tasksWithExamples:tasks.filter(t=>byTask.get(t).length).length,
      positive:samples.filter(s=>s.preferred==='contrast').length,negative:samples.filter(s=>s.preferred==='continue').length},
    primaryFirstTracePerTask:counts(folds.map(f=>f.results[0])),
    secondaryAllTraces:counts(folds.flatMap(f=>f.results)),
    folds};
}

// Apply simple fixed rules to exactly the same reconstructed opportunities.
// These are reporting controls only and are never fed into propose().
function thresholdControl(traces,folds,threshold) {
  const policy=parsePolicy({...seedPolicy(),rules:[{action:'review',when:[
    {feature:'history',op:'gte',value:1},{feature:'repeats',op:'gte',value:threshold}
  ]}]});
  const byJournal=new Map(folds.flatMap(f=>f.results.map(t=>[t.journal,t.tool])));
  const results=traces.map(({task,arm,journal,steps})=>{
    const {tool,outcome,action}=firstIntervention(policy,steps);
    return {task,arm,action,outcome,fixedTool:tool??null,evolvedTool:byJournal.get(journal)??null};
  });
  const first=folds.map(f=>results.find(t=>t.task===f.heldOut));
  return {threshold,primaryFirstTracePerTask:counts(first),secondaryAllTraces:counts(results),
    differentTiming:results.filter(t=>t.evolvedTool!==t.fixedTool)};
}

export function replay() {
  const traces=loadTraces(), tasks=[...new Set(traces.map(t=>t.task))];
  const segmentStart=crossValidate(traces,tasks,{allPrefixes:false});
  return {...provenance,modelCalls:0,
    method:'Leave one task out. Each fold starts empty. Train on the first eligible point per uninterrupted history segment. Replay stops at the first intervention per trace.',
    target:'A further identical archived page on the next tool call. Unknown suffixes are censored.',
    limitations:'Exploratory. Segment sampling was added after inspecting the all-prefix control. Scope comes from the last native receipt. Alternate routes and past switches are unknown and default to zero. Live job state and budgets are incomplete. No causal benefit, success rate or token savings measured.',
    taskCount:tasks.length,traceCount:traces.length,pageCount:traces.reduce((s,t)=>s+t.steps.length,0),
    ...segmentStart,
    fixedThresholdControls:[2,3,5].map(t=>thresholdControl(traces,segmentStart.folds,t)),
    allPrefixesControl:crossValidate(traces,tasks,{allPrefixes:true})};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url)
  console.log(JSON.stringify(replay(),null,2));
