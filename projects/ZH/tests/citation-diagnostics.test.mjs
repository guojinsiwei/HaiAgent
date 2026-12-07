// Synthetic fixtures exercise the registry; no model or GUI calls are performed.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {experienceId} from '../yz_source/src/collaboration-experience.mjs';

const hash=value=>createHash('sha256').update(value).digest('hex');
function fixture(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'jz-citation-diagnostics-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const store=new ExperienceStore(path.join(dir,'store'));store.init(hash('diagnostic unit fixture'));
  const active=store.read().versions[store.read().active];
  const snapshot={taskId:'train-diagnostic',halted:'deadline reached',events:[
    {type:'role_applied',role:'planner',step:0},
    {type:'action_dispatched',step:0},
    {type:'role_applied',role:'monitor',step:1},
    {type:'role_applied',role:'monitor',step:2},
    {type:'halt',reason:'deadline reached',step:2}],
    evidence:{E1:{executed:true,complete:true,receipt_status:'success'},E2:{executed:true,complete:true,receipt_status:'success'},
      E3:{executed:true,complete:false,receipt_status:'unknown'}},
    feedback:[{role:'monitor',step:1,latest_action:{evidence_id:'E1',outcome:'ineffective'}},
      {role:'monitor',step:2,latest_action:{evidence_id:'E2',outcome:'effective'}}],
    collaborationEvolution:{schema_version:1,mode:'enforce',version_id:active.policy_id,experiences:[]}};
  const meta=store.ingest(JSON.stringify(snapshot),'production_snapshot');
  const row={condition:'A route prerequisite remains uncertain',avoid_when:'The current observation verifies it',
    lesson:'Check the prerequisite before repeating a failed route',roles:{planner:'State the missing prerequisite',
      solver:'Observe the prerequisite',monitor:'Report the observed prerequisite'},signals:['prerequisite']};
  const response={experiences:[{...row,id:experienceId(row),sources:[{task_id:snapshot.taskId,snapshot_sha256:meta.snapshot_sha256,
    evidence_ids:['E1'],event_indices:[2],outcome:'ineffective'}]}],retire_ids:[],reason:'Observed prerequisite failure'};
  const input={source_sha256:meta.snapshot_sha256,task:{taskId:snapshot.taskId},existing_experiences:[],
    events:snapshot.events.map((value,index)=>({index,value:structuredClone(value)})),
    evidence:Object.entries(snapshot.evidence).map(([id,value])=>({id,value:structuredClone(value)})),
    feedback:snapshot.feedback.map((value,index)=>({index,value:structuredClone(value)})),
    outcome_support:[
      {evidence_id:'E1',allowed_outcomes:['unknown','ineffective'],supports:[{outcome:'ineffective',feedback_index:0,event_indices:[2]}]},
      {evidence_id:'E2',allowed_outcomes:['unknown','effective'],supports:[{outcome:'effective',feedback_index:1,event_indices:[3]}]},
      {evidence_id:'E3',allowed_outcomes:['unknown'],supports:[]}],
    terminal_facts:{halted:'deadline reached',halt_event_indices:[4]}};
  function persist() {
    const request=JSON.stringify({unit_fixture:true,messages:[{role:'user',content:JSON.stringify(input)}]}),raw=JSON.stringify(response);
    const request_path=path.join(dir,hash(request)+'.request.json'),response_path=path.join(dir,hash(raw)+'.response.json');
    fs.writeFileSync(request_path,request);fs.writeFileSync(response_path,raw);
    return {source_sha256:meta.snapshot_sha256,...structuredClone(response),analysis:{provenance:'real_model',request_sha256:hash(request),
      response_sha256:hash(raw),request_path,response_path}};
  }
  return {store,input,response,persist,citation:response.experiences[0].sources[0]};
}
function rejection(store,persist) {
  const before=fs.readFileSync(store.filename,'utf8');let error;
  try{store.propose(persist());}catch(value){error=value;}
  assert.ok(error,'expected a rejected citation');assert.equal(fs.readFileSync(store.filename,'utf8'),before);
  return error.message;
}
function diagnostic(message) {return JSON.parse(message.slice(message.indexOf('; ')+2));}

test('matching frozen feedback/support and exact terminal facts produce the same candidate',t=>{
  const {store,persist}=fixture(t);assert.equal(store.propose(persist()).quarantined,false);
});
test('wrong Monitor event reports the source task, experience location and original supporting event',t=>{
  const {store,persist,citation}=fixture(t);citation.event_indices=[3];
  const message=rejection(store,persist),details=diagnostic(message);
  assert.match(message,/outcome lacks accepted matching Monitor feedback/);
  assert.equal(details.location,'experiences[0].sources[0]');assert.equal(details.task_id,'train-diagnostic');
  assert.equal(details.evidence_id,'E1');assert.equal(details.claimed_outcome,'ineffective');
  assert.deepEqual(details.required_monitor_event_indices,[2]);
  assert.deepEqual(details.source_monitor_feedback[0].accepted_monitor_events,[{index:2,type:'role_applied',role:'monitor',step:1}]);
  assert.deepEqual(details.cited_monitor_feedback,[{feedback_index:1,step:2,evidence_id:'E2',outcome:'effective'}]);
});
test('wrong outcome keeps the actual opposite Monitor conclusion in the diagnostic',t=>{
  const {store,persist,citation}=fixture(t);citation.outcome='effective';
  const details=diagnostic(rejection(store,persist));
  assert.equal(details.source_monitor_feedback[0].outcome,'ineffective');assert.deepEqual(details.required_monitor_event_indices,[]);
});
test('unknown coordination citations still require a native accepted event and name the available original anchors',t=>{
  const {store,persist,citation}=fixture(t);citation.outcome='unknown';citation.event_indices=[4];
  const message=rejection(store,persist),details=diagnostic(message);
  assert.match(message,/citation needs an accepted native role or action event/);
  assert.equal(details.location,'experiences[0].sources[0]');assert.deepEqual(details.accepted_native_event_indices,[0,1,2,3]);
});
test('incomplete evidence remains rejected and identifies its failed execution facts',t=>{
  const {store,persist,citation}=fixture(t);citation.evidence_ids=['E3'];
  const message=rejection(store,persist),details=diagnostic(message);
  assert.match(message,/complete executed evidence/);assert.equal(details.evidence_id,'E3');assert.equal(details.complete,false);
});
test('unseen citations and invalid source task preserve location without weakening original checks',t=>{
  const {store,persist,citation}=fixture(t);citation.evidence_ids=['E99'];
  assert.match(rejection(store,persist),/citation was not supplied to analysis.*experiences\[0\].sources\[0\].*E99/);
  citation.evidence_ids=['E1'];citation.task_id='forged-task';
  assert.match(rejection(store,persist),/invalid source citation.*forged-task/);
});
test('forged Monitor feedback, duplicate row indices and nonexistent original rows fail closed',t=>{
  const {store,persist,input}=fixture(t),original=structuredClone(input.feedback);
  input.feedback[0].value.latest_action.outcome='effective';assert.match(rejection(store,persist),/feedback differs from frozen source/);
  input.feedback=structuredClone(original);input.feedback.push(input.feedback[0]);assert.match(rejection(store,persist),/feedback differs from frozen source/);
  input.feedback=structuredClone(original);input.feedback[0].index=99;assert.match(rejection(store,persist),/feedback differs from frozen source/);
});
test('derived outcome support rejects invented outcomes and mismatched Monitor or feedback indices',t=>{
  const {store,persist,input}=fixture(t),original=structuredClone(input.outcome_support);
  for(const mutate of [
    rows=>rows[0].allowed_outcomes.push('effective'),
    rows=>rows[0].supports[0].event_indices=[3],
    rows=>rows[0].supports[0].feedback_index=1,
    rows=>rows[2].supports.push({outcome:'effective',feedback_index:0,event_indices:[2]}),
  ]){input.outcome_support=structuredClone(original);mutate(input.outcome_support);assert.match(rejection(store,persist),/outcome support differs/);}
});
test('support cannot claim a source Monitor event omitted from the actual learner input',t=>{
  const {store,persist,input}=fixture(t);input.events=input.events.filter(row=>row.index!==3);
  assert.match(rejection(store,persist),/outcome support differs/);
});
test('terminal facts cannot turn a deadline into retry exhaustion or add unobserved facts',t=>{
  const {store,persist,input}=fixture(t),original=structuredClone(input.terminal_facts);
  input.terminal_facts.halted='retry limit reached';assert.match(rejection(store,persist),/terminal facts differ/);
  input.terminal_facts=structuredClone(original);input.terminal_facts.retry_exhausted=true;assert.match(rejection(store,persist),/terminal facts differ/);
  input.terminal_facts=structuredClone(original);input.terminal_facts.halt_event_indices=[3];assert.match(rejection(store,persist),/terminal facts differ/);
});
test('legacy recorded requests remain accepted without new optional derived fields',t=>{
  const {store,persist,input}=fixture(t);delete input.feedback;delete input.outcome_support;delete input.terminal_facts;
  assert.equal(store.propose(persist()).quarantined,false);
});
