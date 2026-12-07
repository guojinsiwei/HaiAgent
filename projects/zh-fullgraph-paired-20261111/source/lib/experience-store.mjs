// The store preserves source traces and proposals separately from runtime hints.
// Origin labels attest a trusted runner; checks establish integrity, not authorship.
import fs from 'node:fs';
import path from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import {validateExperience,experienceId,configId,validateCollaborationConfig} from '../yz_source/src/collaboration-experience.mjs';
import {assess} from './registry.mjs';
import {validateExecutionPolicy} from '../yz_source/src/runtime-policy.mjs';
import {validateWorkflow} from '../yz_source/src/workflow-evolution.mjs';
import {BASE_MAIN_WORKFLOW} from '../yz_source/src/main-workflow.mjs';
import {enforceWorkflowUpdate,isMainWorkflow} from './workflow-update.mjs';
import {normalizeResponseForRequest} from './workflow-proposal.mjs';

const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const text=x=>typeof x==='string'&&!!x.trim();
const exact=(x,keys)=>object(x)&&Object.keys(x).sort().join(',')===[...keys].sort().join(',');
const check=(ok,msg)=>{if(!ok)throw Error('collaboration store: '+msg);};
const hash=x=>createHash('sha256').update(x).digest('hex');
const stable=x=>Array.isArray(x)?x.map(stable):object(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const digest=x=>hash(JSON.stringify(stable(x)));
const unique=x=>[...new Set(x)].sort();
const versionId=v=>digest(Object.fromEntries(Object.entries(v).filter(([k])=>k!=='id')));
const runtimeRecord=r=>{const {sources,...record}=r;return validateExperience({...record,id:record.id??experienceId(record)});};
const sourceKey=s=>digest(s);

const laneKind=lane=>lane==='task'?'task':'collaboration';
function lanePart(version,lane) {
  const experiences=version.experiences.filter(row=>row.kind===laneKind(lane));
  return lane==='task'?{experiences}:{experiences,workflow:version.workflow??null,
    execution_policy:version.execution_policy??null};
}
function laneRebaseVersion(state,origin,parent,lane) {
  check(['task','workflow'].includes(lane),'invalid learning lane');
  check(origin&&!origin.derivation&&origin.parent&&parent,'original lane candidate required');
  const base=state.versions[origin.parent],proposal=state.proposals[origin.proposal_id]?.proposal;
  check(proposal&&state.proposals[origin.proposal_id].version_id===origin.id,'lane candidate lacks original proposal');
  const kind=laneKind(lane),other=lane==='task'?'workflow':'task';
  check(proposal.experiences.every(row=>row.kind===kind)&&proposal.retire_ids.every(id=>
    base.experiences.some(row=>row.id===id&&row.kind===kind)),'proposal changes another learning lane');
  if(lane==='task')check(!Object.hasOwn(proposal,'workflow')&&!Object.hasOwn(proposal,'execution_policy'),
    'task lane cannot change graph or execution policy');
  check(digest(lanePart(origin,other))===digest(lanePart(base,other)),'candidate changes another learning lane');
  check(digest(origin.experiences.filter(row=>!['task','collaboration'].includes(row.kind)))===
    digest(base.experiences.filter(row=>!['task','collaboration'].includes(row.kind))),'candidate changes unclassified memories');
  check(digest(lanePart(parent,lane))===digest(lanePart(base,lane)),
    'lane rebase conflict: active version already changed this learning lane');
  const experiences=[...parent.experiences.filter(row=>row.kind!==kind),
    ...origin.experiences.filter(row=>row.kind===kind)].sort((a,b)=>a.id.localeCompare(b.id));
  check(experiences.length<=64,'experience capacity exceeded after lane rebase');
  const workflow=lane==='workflow'?origin.workflow:parent.workflow;
  const execution_policy=lane==='workflow'?origin.execution_policy:parent.execution_policy;
  const version={parent:parent.id,generation:parent.generation+1,experiences,
    policy_id:configId(experiences,execution_policy,workflow),
    ...(execution_policy===undefined?{}:{execution_policy}),...(workflow==null?{}:{workflow}),
    training_tasks:unique([...parent.training_tasks,...origin.training_tasks]),
    training_snapshots:unique([...parent.training_snapshots,...origin.training_snapshots]),
    quarantined:parent.quarantined||origin.quarantined,proposal_id:origin.proposal_id,
    derivation:{kind:'lane_rebase',candidate_id:origin.id,parent_id:origin.parent,lane}};
  version.id=versionId(version);return version;
}

function replaceAtomic(source,destination) {
  const wait=new Int32Array(new SharedArrayBuffer(4));
  for(let attempt=0;;attempt++)try{fs.renameSync(source,destination);return;}catch(error){
    if(process.platform!=='win32'||!['EPERM','EACCES','EBUSY'].includes(error.code)||attempt>=7)throw error;
    Atomics.wait(wait,0,0,5*2**attempt);
  }
}
function validateState(s) {
  check(object(s)&&s.schema_version===1&&sha(s.runtime_sha256)&&object(s.versions)&&object(s.sources)&&
    object(s.experience_records)&&object(s.proposals)&&object(s.reports)&&Array.isArray(s.history),'invalid state');
  for(const [id,v] of Object.entries(s.versions)) {
    check(id===v.id&&id===versionId(v)&&Array.isArray(v.experiences)&&v.experiences.length<=64&&
      v.policy_id===configId(v.experiences.map(validateExperience),v.execution_policy,v.workflow)&&typeof v.quarantined==='boolean'&&
      Array.isArray(v.training_tasks)&&v.training_tasks.every(text)&&Array.isArray(v.training_snapshots)&&v.training_snapshots.every(sha),
      'corrupt experience version');
    check(v.parent===null?v.generation===0&&v.experiences.length===0:
      s.versions[v.parent]&&v.generation===s.versions[v.parent].generation+1,'invalid ancestry');
    if(v.parent!==null)enforceWorkflowUpdate(s.versions[v.parent].workflow,v.workflow);
    else if(isMainWorkflow(v.workflow))check(digest(v.workflow)===digest(validateWorkflow(BASE_MAIN_WORKFLOW)),
      'main bootstrap must use the reviewed base workflow');
    if(v.derivation!==undefined) {
      const d=v.derivation;
      check(exact(d,['kind','candidate_id','parent_id','lane'])&&d.kind==='lane_rebase'&&
        s.versions[d.candidate_id]?.parent===d.parent_id,'invalid lane rebase derivation');
      check(digest(v)===digest(laneRebaseVersion(s,s.versions[d.candidate_id],s.versions[v.parent],d.lane)),
        'lane rebase differs from original candidate and parent');
    }
  }
  check(Object.values(s.versions).filter(v=>v.parent===null).length===1&&s.versions[s.active],'invalid active version');
  for(const [id,r] of Object.entries(s.experience_records))check(runtimeRecord(r).id===id&&Array.isArray(r.sources),'corrupt experience record');
  for(const [id,row] of Object.entries(s.sources))check(id===row.snapshot_sha256&&sha(id)&&text(row.task_id)&&
    ['production_snapshot','synthetic'].includes(row.provenance)&&row.path===`sources/${id}.json`,'corrupt source metadata');
  for(const [id,row] of Object.entries(s.proposals))check(id===digest(row.proposal)&&id===row.id&&s.versions[row.version_id],'corrupt proposal');
  for(const [id,row] of Object.entries(s.reports))check(id===digest(row.report)&&id===row.id&&typeof row.eligible==='boolean'&&Array.isArray(row.reasons),'corrupt report');
  check(s.history.length>0,'missing history');
  let previous=null;const activated=new Set();
  for(const [index,h] of s.history.entries()) {
    check(h.from===previous&&s.versions[h.to]&&!s.versions[h.to].quarantined,'invalid activation history');
    if(index===0)check(h.action==='init'&&s.versions[h.to].parent===null,'invalid initial version');
    else if(h.action==='promote')check(s.reports[h.report_id]?.eligible&&s.reports[h.report_id].report.candidate_id===h.to&&
      s.reports[h.report_id].report.parent_id===h.from,'promotion lacks matching report');
    else check(h.action==='rollback'&&activated.has(h.to),'invalid rollback history');
    activated.add(h.to);previous=h.to;
  }
  check(previous===s.active,'active differs from history');return s;
}
function snapshotShape(snapshot) {
  check(object(snapshot)&&text(snapshot.taskId)&&Array.isArray(snapshot.events)&&text(snapshot.halted),'completed task snapshot required');
  check(snapshot.events.some(e=>e.type==='halt'&&e.reason===snapshot.halted),'snapshot needs terminal halt event');
  if(snapshot.collaborationEvolution!=null)validateCollaborationConfig(snapshot.collaborationEvolution);
}
function acceptedEvent(e) {return e?.type==='role_applied'&&['planner','monitor','converter'].includes(e.role)||e?.type==='action_dispatched';}
const coordinationEvent=e=>typeof e?.type==='string'&&(e.type.startsWith('workflow_')||e.type.startsWith('main_workflow_')||[
  'role_unavailable','structured_context_supplied','collaboration_handoff','execution_policy_decision'].includes(e.type));
function acceptedAt(snapshot,index) {
  const event=snapshot.events[index];
  if(acceptedEvent(event))return true;
  if(event?.type!=='collaboration_role_accepted')return false;
  const preceding=snapshot.events.slice(0,index).findLast(e=>e.type==='role_applied');
  return preceding?.step===event.step&&preceding.role===event.role&&['planner','monitor','converter'].includes(event.role);
}
function citationDetail(s,location,extra={}) {
  return JSON.stringify({location,task_id:s?.task_id,snapshot_sha256:s?.snapshot_sha256,
    evidence_ids:s?.evidence_ids,event_indices:s?.event_indices,claimed_outcome:s?.outcome,...extra});
}
function monitorMatches(snapshot,evidenceId) {
  return (snapshot.feedback??[]).flatMap((feedback,feedback_index)=>{
    if(feedback.role!=='monitor'||feedback.latest_action?.evidence_id!==evidenceId)return [];
    const events=snapshot.events.flatMap((event,index)=>acceptedAt(snapshot,index)&&event.role==='monitor'&&event.step===feedback.step?
      [{index,type:event.type,role:event.role,step:event.step}]:[]);
    return [{feedback_index,step:feedback.step,outcome:feedback.latest_action.outcome,accepted_monitor_events:events}];
  });
}
function validateCitation(s,snapshot,metadata,location='source') {
  const verify=(ok,message,extra)=>check(ok,message+'; '+citationDetail(s,location,{source_task_id:snapshot.taskId,...extra}));
  verify(exact(s,['task_id','snapshot_sha256','evidence_ids','event_indices','outcome'])&&s.task_id===snapshot.taskId&&
    s.snapshot_sha256===metadata.snapshot_sha256&&Array.isArray(s.evidence_ids)&&s.evidence_ids.length<=16&&
    s.evidence_ids.every(id=>typeof id==='string'&&/^E\d+$/.test(id)&&snapshot.evidence?.[id])&&
    new Set(s.evidence_ids).size===s.evidence_ids.length&&Array.isArray(s.event_indices)&&s.event_indices.length>0&&
    s.event_indices.length<=32&&s.event_indices.every(i=>Number.isSafeInteger(i)&&i>=0&&snapshot.events[i])&&
    new Set(s.event_indices).size===s.event_indices.length&&['effective','ineffective','unknown'].includes(s.outcome),'invalid source citation');
  if(!s.event_indices.some(i=>acceptedAt(snapshot,i)))verify(false,'citation needs an accepted native role or action event',
    {accepted_native_event_indices:snapshot.events.flatMap((_,i)=>acceptedAt(snapshot,i)?[i]:[])});
  if(s.outcome!=='unknown') {
    verify(s.evidence_ids.length>0,'semantic outcome needs executed evidence');
    for(const id of s.evidence_ids) {
      const row=snapshot.evidence[id];
      verify(row.executed===true&&row.complete===true&&['success','unknown'].includes(row.receipt_status),'outcome requires complete executed evidence',
        {evidence_id:id,executed:row.executed,complete:row.complete,receipt_status:row.receipt_status});
      const accepted=s.event_indices.filter(i=>acceptedAt(snapshot,i)).map(i=>snapshot.events[i]).filter(e=>e.role==='monitor');
      if(!accepted.some(e=>(snapshot.feedback??[]).some(f=>f.role==='monitor'&&f.step===e.step&&
        f.latest_action?.evidence_id===id&&f.latest_action.outcome===s.outcome))) {
        const matches=monitorMatches(snapshot,id);
        verify(false,'outcome lacks accepted matching Monitor feedback',{evidence_id:id,
          source_monitor_feedback:matches,
          required_monitor_event_indices:matches.filter(f=>f.outcome===s.outcome).flatMap(f=>f.accepted_monitor_events.map(e=>e.index)),
          cited_monitor_feedback:(snapshot.feedback??[]).flatMap((f,feedback_index)=>f.role==='monitor'&&accepted.some(e=>e.step===f.step)?
            [{feedback_index,step:f.step,evidence_id:f.latest_action?.evidence_id,outcome:f.latest_action?.outcome}]:[])});
      }
    }
  }
  return structuredClone(s);
}
function proposalCitations(proposal) {
  return [...proposal.experiences.flatMap((experience,i)=>(experience.sources??[]).map((citation,j)=>({citation,location:`experiences[${i}].sources[${j}]`}))),
    ...(proposal.policy_sources??[]).map((citation,i)=>({citation,location:`policy_sources[${i}]`})),
    ...(proposal.workflow_sources??[]).map((citation,i)=>({citation,location:`workflow_sources[${i}]`}))];
}
function validateLearningFeedback(input,source,withoutMedia) {
  const context=JSON.stringify({task_id:source.snapshot.taskId,snapshot_sha256:source.meta.snapshot_sha256});
  if(Object.hasOwn(input,'feedback'))check(Array.isArray(input.feedback)&&input.feedback.every(row=>object(row)&&
    Number.isSafeInteger(row.index)&&row.index>=0&&source.snapshot.feedback?.[row.index]&&row.value?.role==='monitor'&&
    object(row.value.latest_action)&&digest(row.value)===digest(withoutMedia(source.snapshot.feedback[row.index])))&&
    new Set(input.feedback.map(row=>row.index)).size===input.feedback.length,'analysis feedback differs from frozen source; '+context);
  if(Object.hasOwn(input,'outcome_support')) {
    check(Array.isArray(input.feedback),'outcome support requires frozen feedback; '+context);
    const expected=[...input.evidence].sort((a,b)=>a.id.localeCompare(b.id)).map(({id,value})=>{
      const supports=value.executed===true&&value.complete===true&&['success','unknown'].includes(value.receipt_status)?
        [...input.feedback].sort((a,b)=>a.index-b.index).flatMap(({index,value:feedback})=>{
          if(feedback.latest_action.evidence_id!==id||!['effective','ineffective'].includes(feedback.latest_action.outcome))return [];
          const event_indices=input.events.filter(row=>acceptedAt(source.snapshot,row.index)&&row.value.role==='monitor'&&
            row.value.step===feedback.step).map(row=>row.index).sort((a,b)=>a-b);
          return event_indices.length?[{outcome:feedback.latest_action.outcome,feedback_index:index,event_indices}]:[];
        }):[];
      return {evidence_id:id,allowed_outcomes:['unknown',...['effective','ineffective'].filter(outcome=>supports.some(s=>s.outcome===outcome))],supports};
    });
    check(digest(input.outcome_support)===digest(expected),'analysis outcome support differs from frozen Monitor feedback; '+context);
  }
  if(Object.hasOwn(input,'terminal_facts'))check(digest(input.terminal_facts)===digest({halted:source.snapshot.halted,
    halt_event_indices:input.events.filter(row=>row.value.type==='halt'&&row.value.reason===source.snapshot.halted).map(row=>row.index).sort((a,b)=>a-b)}),
    'analysis terminal facts differ from frozen source; '+context);
}
function observations(snapshot) {
  const count=type=>snapshot.events.filter(e=>e.type===type).length;
  const outcomes=snapshot.events.filter(e=>e.type==='collaboration_outcome');
  return {exposures:count('collaboration_exposure'),delivered_exposures:snapshot.events.filter(e=>e.type==='collaboration_exposure'&&e.delivered).length,
    handoffs:count('collaboration_handoff'),accepted_actions:count('collaboration_action'),observed_actions:count('collaboration_observation'),
    effective:outcomes.filter(e=>e.eligible_feedback&&e.outcome==='effective').length,
    ineffective:outcomes.filter(e=>e.eligible_feedback&&e.outcome==='ineffective').length,causal_benefit_proven:false};
}
function parseResponse(bytes) {
  let value=bytes.toString('utf8').trim();
  if(value.startsWith('```')) {const match=value.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/);check(match,'invalid fenced analysis response');value=match[1];}
  return JSON.parse(value);
}
function comparableProposal(p) {
  return {experiences:p.experiences.map(row=>({...runtimeRecord(row),sources:row.sources})),retire_ids:p.retire_ids,reason:p.reason,
    ...(Object.hasOwn(p,'execution_policy')?{execution_policy:validateExecutionPolicy(p.execution_policy),policy_sources:p.policy_sources}:{}),
    ...(Object.hasOwn(p,'workflow')?{workflow:validateWorkflow(p.workflow),workflow_sources:p.workflow_sources}:{})};
}
function learningInput(requestBytes,source,proposal,resolveSource,historicalConfigs=new Set()) {
  const request=JSON.parse(requestBytes.toString('utf8'));
  const users=request.messages?.filter(row=>row.role==='user');
  check(Array.isArray(users)&&users.length>=1&&users.every(row=>typeof row.content==='string'),'analysis request needs recorded user payloads');
  // The first user message contains the frozen JSON; later user messages may
  // reiterate instructions, but cannot supply a competing trajectory payload.
  const input=JSON.parse(users[0].content);
  for(const row of users.slice(1)) {
    let extra;try{extra=JSON.parse(row.content);}catch{continue;}
    check(!object(extra)||!('source_sha256' in extra||'events' in extra||'evidence' in extra),
      'analysis request has multiple trajectory payloads');
  }
  check(input.source_sha256===source.meta.snapshot_sha256&&input.task?.taskId===source.snapshot.taskId&&
    Array.isArray(input.events)&&Array.isArray(input.evidence)&&Array.isArray(input.existing_experiences),'analysis request not bound to source task');
  if(input.learning_lane!==undefined) {
    const lane=input.learning_lane;
    check(exact(lane,['name','independent_model_call','other_lane_output_supplied'])&&
      ['task','workflow'].includes(lane.name)&&lane.independent_model_call===true&&lane.other_lane_output_supplied===false,
      'invalid independent learning lane');
    const kind=laneKind(lane.name);
    check(proposal.experiences.every(row=>row.kind===kind)&&proposal.retire_ids.every(id=>
      input.existing_experiences.some(row=>row.id===id&&row.kind===kind)),'analysis changes another learning lane');
    if(lane.name==='task')check(!Object.hasOwn(proposal,'workflow')&&!Object.hasOwn(proposal,'execution_policy'),
      'task analysis cannot change workflow or execution policy');
  }
  const withoutMedia=value=>Array.isArray(value)?value.map(withoutMedia):object(value)?Object.fromEntries(
    Object.entries(value).filter(([k])=>!['dataUrl','data_url','base64','screenshot','images'].includes(k)).map(([k,v])=>[k,withoutMedia(v)])):value;
  check(input.events.every(row=>Number.isSafeInteger(row.index)&&row.index>=0&&source.snapshot.events[row.index]&&
    digest(row.value)===digest(withoutMedia(source.snapshot.events[row.index])))&&
    input.evidence.every(row=>source.snapshot.evidence?.[row.id]&&digest(row.value)===digest(withoutMedia(source.snapshot.evidence[row.id]))),
    'analysis trace differs from frozen source');
  validateLearningFeedback(input,source,withoutMedia);
  const supplied=new Map([[input.source_sha256,input]]);
  if(Object.hasOwn(input,'batch_trajectories')) {
    check(Array.isArray(input.batch_trajectories)&&input.batch_trajectories.length>=1&&input.batch_trajectories.length<=15&&
      typeof resolveSource==='function','invalid learning batch');
    const tasks=new Set([source.snapshot.taskId]);
    for(const item of input.batch_trajectories) {
      check(object(item)&&!Object.hasOwn(item,'batch_trajectories')&&!Object.hasOwn(item,'historical_trajectories')&&!supplied.has(item.source_sha256),'duplicate or nested batch source');
      const next=resolveSource(item.source_sha256);
      check(!tasks.has(next.snapshot.taskId),'duplicate task in learning batch');tasks.add(next.snapshot.taskId);
      check(next.meta.provenance===source.meta.provenance&&
        digest(next.snapshot.collaborationEvolution??null)===digest(source.snapshot.collaborationEvolution??null),
        'batch source version or provenance mismatch');
      check(next.snapshot.events.some(acceptedEvent),'batch source has no accepted native role/action');
      for(const [key,field] of [['existing_workflow','workflow'],['existing_execution_policy','execution_policy']])
        if(Object.hasOwn(item,key))check(digest(item[key])===digest(next.snapshot.collaborationEvolution?.[field]??null),
          'batch input differs from source configuration');
      learningInput(Buffer.from(JSON.stringify({messages:[{role:'user',content:JSON.stringify(item)}]})),next,
        {experiences:[],retire_ids:[]},resolveSource,historicalConfigs);
      supplied.set(item.source_sha256,item);
    }
  }
  if(Object.hasOwn(input,'historical_trajectories')) {
    check(Array.isArray(input.historical_trajectories)&&typeof resolveSource==='function','invalid historical trajectories');
    const allowed=new Set((input.learning_context?.hypotheses??[]).flatMap(row=>
      (row.experience?.sources??[]).map(c=>c.snapshot_sha256)));
    const retrieved=input.retrieved_history_sha256??[];
    check(Array.isArray(retrieved)&&retrieved.length<=3&&unique(retrieved).length===retrieved.length&&
      retrieved.every(id=>sha(id)&&input.historical_trajectories.some(item=>item.source_sha256===id))&&
      (!retrieved.length||Array.isArray(input.batch_trajectories)),'invalid retrieved history sources');
    for(const id of retrieved)allowed.add(id);
    const tasks=new Set([...supplied.values()].map(row=>row.task.taskId));
    for(const item of input.historical_trajectories) {
      check(object(item)&&!Object.hasOwn(item,'batch_trajectories')&&!Object.hasOwn(item,'historical_trajectories')&&
        !Object.hasOwn(item,'learning_context')&&!supplied.has(item.source_sha256),'duplicate or nested historical source');
      check(allowed.has(item.source_sha256),'historical source lacks supplied collaboration provenance');
      const historical=resolveSource(item.source_sha256);
      check(historical.meta.provenance==='production_snapshot'&&source.meta.provenance===historical.meta.provenance,
        'historical source provenance mismatch');
      check(historicalConfigs.has(historical.snapshot.collaborationEvolution?.version_id),
        'historical source does not belong to an activated registry configuration');
      check(!tasks.has(historical.snapshot.taskId),'duplicate task in historical trajectories');tasks.add(historical.snapshot.taskId);
      for(const [key,field] of [['existing_workflow','workflow'],['existing_execution_policy','execution_policy']])
        if(Object.hasOwn(item,key))check(digest(item[key])===digest(historical.snapshot.collaborationEvolution?.[field]??null),
          'historical input differs from source configuration');
      learningInput(Buffer.from(JSON.stringify({messages:[{role:'user',content:JSON.stringify(item)}]})),historical,
        {experiences:[],retire_ids:[]},resolveSource,historicalConfigs);
      supplied.set(item.source_sha256,item);
    }
  }
  for(const {citation,location} of proposalCitations(proposal)) {
    const shown=supplied.get(citation?.snapshot_sha256);
    check(shown&&Array.isArray(citation.event_indices)&&citation.event_indices.every(i=>shown.events.some(row=>row.index===i))&&
      Array.isArray(citation.evidence_ids)&&citation.evidence_ids.every(id=>shown.evidence.some(row=>row.id===id)),
      'citation was not supplied to analysis; '+citationDetail(citation,location));
  }
  const existing=new Map(input.existing_experiences.map(row=>[validateExperience(row).id,row]));
  const pinned=new Map((source.snapshot.collaborationEvolution?.experiences??[]).map(row=>[row.id,row]));
  check(existing.size===input.existing_experiences.length&&[...existing].every(([id,row])=>pinned.has(id)&&digest(row)===digest(pinned.get(id))),
    'analysis experiences differ from source-task version');
  if(Object.hasOwn(input,'experience_groups'))check(digest(input.experience_groups)===digest(Object.fromEntries(
    ['task','collaboration','legacy'].map(kind=>[kind,input.existing_experiences.filter(row=>(row.kind??'legacy')===kind).map(row=>row.id)]))),
    'analysis experience groups differ from supplied records');
  check(proposal.retire_ids.every(id=>existing.has(id)&&pinned.has(id)&&digest(existing.get(id))===digest(pinned.get(id))),
    'retired experience was not supplied from the source task');
  if(Object.hasOwn(proposal,'execution_policy'))check(Object.hasOwn(input,'existing_execution_policy')&&
    digest(input.existing_execution_policy)===digest(source.snapshot.collaborationEvolution?.execution_policy??null),
    'execution policy update requires the exact source-task policy in learning input');
  if(Object.hasOwn(proposal,'workflow'))check(Object.hasOwn(input,'existing_workflow')&&
    digest(input.existing_workflow)===digest(source.snapshot.collaborationEvolution?.workflow??null),
    'workflow update requires the exact source-task workflow in learning input');
  return input;
}

export class ExperienceStore {
  constructor(directory) {this.directory=path.resolve(directory);this.filename=path.join(this.directory,'experience-store.json');this.lock=path.join(this.directory,'.experience-store.lock');}
  read() {return structuredClone(validateState(JSON.parse(fs.readFileSync(this.filename,'utf8'))));}
  _transaction(fn) {
    fs.mkdirSync(this.directory,{recursive:true});let fd;
    try{fd=fs.openSync(this.lock,'wx');}catch(error){if(error.code==='EEXIST')throw Error('collaboration store: locked; inspect concurrent or interrupted writer');throw error;}
    const temporary=path.join(this.directory,`.experience-store-${randomUUID()}.tmp`);
    try {
      const {state,result}=fn(fs.existsSync(this.filename)?this.read():null);validateState(state);
      const out=fs.openSync(temporary,'wx');try{fs.writeFileSync(out,JSON.stringify(state,null,2)+'\n');fs.fsyncSync(out);}finally{fs.closeSync(out);}
      replaceAtomic(temporary,this.filename);return structuredClone(result);
    } finally {if(fs.existsSync(temporary))fs.unlinkSync(temporary);fs.closeSync(fd);fs.unlinkSync(this.lock);}
  }
  _preserve(relative,bytes,expected) {
    check(hash(bytes)===expected,'artifact hash mismatch');const filename=path.join(this.directory,relative);
    fs.mkdirSync(path.dirname(filename),{recursive:true});
    if(fs.existsSync(filename)){check(hash(fs.readFileSync(filename))===expected,'immutable artifact changed');return;}
    const fd=fs.openSync(filename,'wx');try{fs.writeFileSync(fd,bytes);fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
  }
  _source(state,id) {
    const meta=state.sources[id];check(meta,'unknown source snapshot');
    const bytes=fs.readFileSync(path.join(this.directory,meta.path));check(hash(bytes)===id,'source snapshot hash mismatch');
    const snapshot=JSON.parse(bytes);snapshotShape(snapshot);check(snapshot.taskId===meta.task_id,'source task mismatch');return {snapshot,meta};
  }
  _historicalConfigs(state) {return new Set(state.history.map(row=>state.versions[row.to].policy_id));}
  _hypothesis(state,proposalId,experienceId) {
    const row=state.proposals[proposalId],version=state.versions[row?.version_id],proposal=row?.proposal;
    check(version&&!version.quarantined&&proposal.analysis.provenance==='real_model'&&
      text(proposal.analysis.request_path)&&text(proposal.analysis.response_path)&&
      proposalCitations(proposal).every(({citation})=>state.sources[citation.snapshot_sha256]?.provenance==='production_snapshot'),
      'collaboration hypothesis needs an attested candidate');
    const record=proposal.experiences.find(r=>r.id===experienceId&&r.kind==='collaboration');
    check(record&&version.experiences.some(r=>r.id===record.id),'unknown collaboration hypothesis');
    const request=fs.readFileSync(path.join(this.directory,proposal.analysis.request_path));
    const response=fs.readFileSync(path.join(this.directory,proposal.analysis.response_path));
    check(hash(request)===proposal.analysis.request_sha256&&hash(response)===proposal.analysis.response_sha256,
      'hypothesis analysis artifact hash mismatch');
    check(digest(comparableProposal(normalizeResponseForRequest(parseResponse(response),request)))===digest(comparableProposal(proposal)),
      'hypothesis differs from raw analysis response');
    const source=this._source(state,proposal.source_sha256);
    check(source.meta.provenance==='production_snapshot','synthetic hypothesis source');
    learningInput(request,source,proposal,id=>this._source(state,id),this._historicalConfigs(state));
    for(const [i,citation] of record.sources.entries()) {
      const {snapshot,meta}=this._source(state,citation.snapshot_sha256);
      check(meta.provenance==='production_snapshot','synthetic hypothesis citation');
      validateCitation(citation,snapshot,meta,`experiences[${proposal.experiences.indexOf(record)}].sources[${i}]`);
    }
    return {status:'unvalidated_hypothesis',candidate_version_id:version.id,proposal_id:proposalId,
      experience:structuredClone(record)};
  }
  learningContext() {
    const state=this.read(),active=state.versions[state.active],hypotheses=[];
    for(const row of Object.values(state.proposals).reverse()) {
      const version=state.versions[row.version_id];
      if(version.quarantined||row.proposal.analysis.provenance!=='real_model'||
        !text(row.proposal.analysis.request_path)||!text(row.proposal.analysis.response_path)||
        state.sources[row.proposal.source_sha256]?.provenance!=='production_snapshot'||
        proposalCitations(row.proposal).some(({citation})=>state.sources[citation.snapshot_sha256]?.provenance!=='production_snapshot'))continue;
      for(const record of row.proposal.experiences) {
        if(record.kind!=='collaboration'||record.sources.some(c=>state.sources[c.snapshot_sha256]?.provenance!=='production_snapshot'))continue;
        const value=this._hypothesis(state,row.id,record.id);
        // Repeated text can carry new source observations. Preserve each
        // attested proposal occurrence; the caller selects by input-byte budget.
        hypotheses.push(value);
      }
    }
    return {schema_version:1,active_version_id:active.id,active_config_id:active.policy_id,hypotheses};
  }
  _learningContextSources(state,context,parent) {
    if(context===undefined)return [];
    check(exact(context,['schema_version','active_version_id','active_config_id','hypotheses'])&&context.schema_version===1&&
      context.active_version_id===parent.id&&context.active_config_id===parent.policy_id&&
      Array.isArray(context.hypotheses),'invalid collaboration learning context');
    const ids=new Set(),versions=[];
    for(const row of context.hypotheses) {
      const key=object(row)&&object(row.experience)?`${row.proposal_id}:${row.experience.id}`:null;
      check(key&&!ids.has(key),'duplicate or malformed collaboration hypothesis');ids.add(key);
      const actual=this._hypothesis(state,row.proposal_id,row.experience.id);
      check(digest(row)===digest(actual),'collaboration hypothesis differs from registry source');
      versions.push(state.versions[actual.candidate_version_id]);
    }
    return versions;
  }
  init(runtimeSha256,{mainWorkflow=false}={}) {
    check(sha(runtimeSha256),'runtime source SHA-256 required');
    check(typeof mainWorkflow==='boolean','mainWorkflow must be boolean');
    return this._transaction(old=>{
      if(old){check(old.runtime_sha256===runtimeSha256,'runtime source already pinned');
        if(mainWorkflow)check(isMainWorkflow(old.versions[old.active].workflow),'existing registry cannot migrate via init');
        return {state:old,result:old};}
      const workflow=mainWorkflow?validateWorkflow(BASE_MAIN_WORKFLOW):undefined;
      const v={parent:null,generation:0,experiences:[],policy_id:configId([],undefined,workflow),
        ...(workflow?{workflow}:{}),training_tasks:[],training_snapshots:[],quarantined:false};v.id=versionId(v);
      const state={schema_version:1,runtime_sha256:runtimeSha256,active:v.id,versions:{[v.id]:v},sources:{},experience_records:{},proposals:{},reports:{},
        history:[{action:'init',from:null,to:v.id,at:new Date().toISOString()}]};return {state,result:state};
    });
  }
  ingest(snapshotBytes,provenance='synthetic') {
    check(['production_snapshot','synthetic'].includes(provenance),'invalid source provenance');
    const bytes=Buffer.from(snapshotBytes),snapshot=JSON.parse(bytes),id=hash(bytes);snapshotShape(snapshot);
    return this._transaction(state=>{
      check(state,'initialize store first');const existing=state.sources[id];
      if(existing)check(existing.provenance===provenance,'same snapshot cannot change provenance');
      this._preserve(`sources/${id}.json`,bytes,id);
      const meta={snapshot_sha256:id,task_id:snapshot.taskId,path:`sources/${id}.json`,provenance,halt_reason:snapshot.halted,
        observations:observations(snapshot),policy_id:snapshot.collaborationEvolution?.version_id??null};
      if(!existing)state.sources[id]=meta;
      return {state,result:{...state.sources[id],duplicate:!!existing}};
    });
  }
  propose(input) {
    const updatingPolicy=Object.hasOwn(input,'execution_policy');
    const updatingWorkflow=Object.hasOwn(input,'workflow');
    check(exact(input,['source_sha256','experiences','retire_ids','reason','analysis',...(updatingPolicy?['execution_policy','policy_sources']:[]),...(updatingWorkflow?['workflow','workflow_sources']:[])])&&sha(input.source_sha256)&&
      Array.isArray(input.experiences)&&input.experiences.length<=64&&Array.isArray(input.retire_ids)&&input.retire_ids.every(sha)&&
      unique(input.retire_ids).length===input.retire_ids.length&&text(input.reason)&&input.reason.length<=4000,'invalid candidate proposal');
    check(object(input.analysis)&&['real_model','synthetic'].includes(input.analysis.provenance)&&sha(input.analysis.request_sha256)&&
      sha(input.analysis.response_sha256)&&Object.keys(input.analysis).every(k=>['provenance','request_sha256','response_sha256','request_path','response_path'].includes(k)),
      'invalid analysis record');
    if(updatingPolicy) {
      check(object(input.execution_policy),'execution policy object required; use empty rules to clear');
      validateExecutionPolicy(input.execution_policy);
      check(Array.isArray(input.policy_sources)&&input.policy_sources.length>0&&input.policy_sources.length<=32,'execution policy needs source citations');
    }
    if(updatingWorkflow) {
      check(input.workflow===null||object(input.workflow),'workflow must be an object or null to clear');
      validateWorkflow(input.workflow);
      check(Array.isArray(input.workflow_sources)&&input.workflow_sources.length>0&&input.workflow_sources.length<=32,'workflow needs source citations');
    }
    return this._transaction(state=>{
      check(state,'initialize store first');const parent=state.versions[state.active],source=this._source(state,input.source_sha256);
      const workflow=updatingWorkflow?validateWorkflow(input.workflow):parent.workflow;
      enforceWorkflowUpdate(parent.workflow,workflow);
      const sourceConfig=source.snapshot.collaborationEvolution;
      if(sourceConfig)check(sourceConfig.version_id===parent.policy_id,'stale task experience version; source retained for offline review');
      else check(parent.parent===null&&parent.experiences.length===0&&!parent.workflow,'legacy source may bootstrap only the empty initial version');
      check(source.snapshot.events.some(acceptedEvent),'source has no accepted native role/action');
      const analysis={provenance:input.analysis.provenance,request_sha256:input.analysis.request_sha256,response_sha256:input.analysis.response_sha256};
      let artifactsVerified=false,hypothesisVersions=[],analyzedSources=new Set([input.source_sha256]);
      if(input.analysis.request_path||input.analysis.response_path) {
        check(text(input.analysis.request_path)&&text(input.analysis.response_path),'both analysis artifact paths required');
        const request=fs.readFileSync(input.analysis.request_path),response=fs.readFileSync(input.analysis.response_path);
        check(hash(request)===analysis.request_sha256&&hash(response)===analysis.response_sha256,'analysis artifact hash mismatch');
        check(digest(comparableProposal(normalizeResponseForRequest(parseResponse(response),request)))===digest(comparableProposal(input)),'proposal differs from raw analysis response');
        const shown=learningInput(request,source,input,id=>this._source(state,id),this._historicalConfigs(state));
        analyzedSources=new Set([input.source_sha256,...(shown.batch_trajectories??[]).map(row=>row.source_sha256),
          ...(shown.historical_trajectories??[]).map(row=>row.source_sha256)]);
        hypothesisVersions=this._learningContextSources(state,shown.learning_context,parent);
        analysis.request_path=`analyses/${analysis.request_sha256}.request.json`;
        analysis.response_path=`analyses/${analysis.response_sha256}.response.txt`;
        this._preserve(analysis.request_path,request,analysis.request_sha256);this._preserve(analysis.response_path,response,analysis.response_sha256);artifactsVerified=true;
      }
      let quarantined=parent.quarantined||source.meta.provenance!=='production_snapshot'||analysis.provenance!=='real_model'||!artifactsVerified;
      const records=input.experiences.map((row,experienceIndex)=>{
        const record=runtimeRecord(row);check(Array.isArray(row.sources)&&row.sources.length>0&&row.sources.length<=32,'experience needs source citations');
        const sources=row.sources.map((c,citationIndex)=>{const {snapshot,meta}=this._source(state,c.snapshot_sha256);
          quarantined ||= meta.provenance!=='production_snapshot';return validateCitation(c,snapshot,meta,`experiences[${experienceIndex}].sources[${citationIndex}]`);});
        check(sources.some(c=>analyzedSources.has(c.snapshot_sha256)),'new experience must cite analyzed task');
        return {...record,sources};
      });
      const policySources=(input.policy_sources??[]).map((c,i)=>{const {snapshot,meta}=this._source(state,c.snapshot_sha256);
        quarantined ||= meta.provenance!=='production_snapshot';return validateCitation(c,snapshot,meta,`policy_sources[${i}]`);});
      if(updatingPolicy)check(policySources.some(c=>analyzedSources.has(c.snapshot_sha256)),'execution policy must cite analyzed task');
      const executionPolicy=updatingPolicy?validateExecutionPolicy(input.execution_policy):parent.execution_policy;
      const workflowSources=(input.workflow_sources??[]).map((c,i)=>{const {snapshot,meta}=this._source(state,c.snapshot_sha256);
        quarantined ||= meta.provenance!=='production_snapshot';return validateCitation(c,snapshot,meta,`workflow_sources[${i}]`);});
      if(updatingWorkflow) {
        check(workflowSources.some(c=>analyzedSources.has(c.snapshot_sha256)),'workflow must cite analyzed task');
        check(workflowSources.some(c=>{const {snapshot}=this._source(state,c.snapshot_sha256);
          return c.event_indices.some(index=>coordinationEvent(snapshot.events[index]));}),
          'workflow update requires cited coordination evidence, not only a task action outcome');
      }
      check(unique(records.map(r=>r.id)).length===records.length,'duplicate experience ids in proposal');
      const ids=new Set(parent.experiences.map(r=>r.id));
      check(input.retire_ids.every(id=>ids.has(id)),'retirement requires an active experience');
      const byId=new Map(parent.experiences.filter(r=>!input.retire_ids.includes(r.id)).map(r=>[r.id,r]));
      for(const row of records) {
        const record=runtimeRecord(row);byId.set(row.id,record);
        const previous=state.experience_records[row.id];
        const sources=new Map([...(previous?.sources??[]),...row.sources].map(s=>[sourceKey(s),s]));
        state.experience_records[row.id]={...record,sources:[...sources.values()].sort((a,b)=>sourceKey(a).localeCompare(sourceKey(b)))};
      }
      const experiences=[...byId.values()].sort((a,b)=>a.id.localeCompare(b.id));check(experiences.length<=64,'experience capacity exceeded; retire or merge entries');
      const proposal={source_sha256:input.source_sha256,experiences:records,retire_ids:input.retire_ids,reason:input.reason,analysis,
        ...(updatingPolicy?{execution_policy:executionPolicy,policy_sources:policySources}:{}),
        ...(updatingWorkflow?{workflow,workflow_sources:workflowSources}:{})};
      const proposalId=digest(proposal),existing=state.proposals[proposalId];
      if(existing)return {state,result:{...state.versions[existing.version_id],duplicate:true}};
      const policy_id=configId(experiences,executionPolicy,workflow);
      if(policy_id===parent.policy_id){state.proposals[proposalId]={id:proposalId,proposal,version_id:parent.id};return {state,result:{...parent,unchanged:true,proposal_quarantined:quarantined}};}
      // Every observed production task is selection data, even if it yielded no new rule.
      const allSources=Object.values(state.sources).filter(s=>analyzedSources.has(s.snapshot_sha256)||s.provenance==='production_snapshot'||records.some(r=>r.sources.some(c=>c.snapshot_sha256===s.snapshot_sha256))||[...policySources,...workflowSources].some(c=>c.snapshot_sha256===s.snapshot_sha256));
      const v={parent:parent.id,generation:parent.generation+1,experiences,policy_id,
        ...(executionPolicy===undefined?{}:{execution_policy:executionPolicy}),
        ...(workflow==null?{}:{workflow}),
        training_tasks:unique([...parent.training_tasks,...allSources.map(s=>s.task_id),...hypothesisVersions.flatMap(v=>v.training_tasks)]),
        training_snapshots:unique([...parent.training_snapshots,...allSources.map(s=>s.snapshot_sha256),...hypothesisVersions.flatMap(v=>v.training_snapshots)]),quarantined,proposal_id:proposalId};
      v.id=versionId(v);state.versions[v.id]=v;state.proposals[proposalId]={id:proposalId,proposal,version_id:v.id};
      return {state,result:v};
    });
  }
  _attestVersion(state,version,visited=new Set()) {
    if(!version||visited.has(version.id))return;
    visited.add(version.id);
    if(version.derivation) {
      const origin=state.versions[version.derivation.candidate_id];
      check(digest(version)===digest(laneRebaseVersion(state,origin,state.versions[version.parent],version.derivation.lane)),
        'lane rebase differs from original candidate and parent');
      this._attestVersion(state,origin,visited);
    } else {
      const proposal=state.proposals[version.proposal_id]?.proposal;
      if(proposal) {
        const request=fs.readFileSync(path.join(this.directory,proposal.analysis.request_path));
        const response=fs.readFileSync(path.join(this.directory,proposal.analysis.response_path));
        check(hash(request)===proposal.analysis.request_sha256&&hash(response)===proposal.analysis.response_sha256,
          'analysis artifact hash mismatch');
        check(digest(comparableProposal(normalizeResponseForRequest(parseResponse(response),request)))===
          digest(comparableProposal(proposal)),'proposal differs from raw analysis response');
        const source=this._source(state,proposal.source_sha256),parent=state.versions[version.parent];
        if(source.snapshot.collaborationEvolution)check(source.snapshot.collaborationEvolution.version_id===parent.policy_id,
          'original analysis parent differs from source version');
        const shown=learningInput(request,source,proposal,id=>this._source(state,id),this._historicalConfigs(state));
        this._learningContextSources(state,shown.learning_context,parent);
        for(const {citation,location} of proposalCitations(proposal)) {
          const {snapshot,meta}=this._source(state,citation.snapshot_sha256);
          validateCitation(citation,snapshot,meta,location);
        }
      }
    }
    for(const id of version.training_snapshots)this._source(state,id);
    this._attestVersion(state,state.versions[version.parent],visited);
  }
  rebase(candidateId,lane) {
    check(sha(candidateId)&&['task','workflow'].includes(lane),'invalid lane rebase request');
    return this._transaction(state=>{
      check(state,'initialize store first');
      const candidate=state.versions[candidateId],parent=state.versions[state.active];
      check(candidate&&!candidate.quarantined,'attested lane candidate required');
      const origin=candidate.derivation?state.versions[candidate.derivation.candidate_id]:candidate;
      const validated=laneRebaseVersion(state,origin,state.versions[origin.parent],lane);
      check(validated.quarantined===false,'quarantined lane cannot be rebased');
      this._attestVersion(state,origin);
      const proposal=state.proposals[origin.proposal_id].proposal;
      const request=JSON.parse(fs.readFileSync(path.join(this.directory,proposal.analysis.request_path)));
      const shown=JSON.parse(request.messages.find(row=>row.role==='user').content);
      check(shown.learning_lane?.name===lane,'rebase requires an explicitly independent original learning lane');
      if(candidate.id===state.active||candidate.parent===state.active)return {state,result:candidate};
      const version=laneRebaseVersion(state,origin,parent,lane);
      if(!state.versions[version.id])state.versions[version.id]=version;
      return {state,result:state.versions[version.id]};
    });
  }
  _assess(state,report) {
    const candidate=state.versions[report?.candidate_id];
    if(candidate?.quarantined)return {eligible:false,reasons:['synthetic or unattested learning candidate is quarantined']};
    try {
      if(candidate) {
        const parent=state.versions[candidate.parent];
        enforceWorkflowUpdate(parent?.workflow,candidate.workflow);
        this._attestVersion(state,candidate);
      }
      return assess(state,report);
    }catch(error){return {eligible:false,reasons:[error.message]};}
  }
  evaluate(report) {
    check(object(report),'evaluation report required');return this._transaction(state=>{
      check(state,'initialize store first');const id=digest(report),verdict=this._assess(state,report);
      if(!state.reports[id])state.reports[id]={id,report:structuredClone(report),...verdict};return {state,result:{id,...verdict}};
    });
  }
  promote(reportId) {
    return this._transaction(state=>{
      check(state,'initialize store first');const row=state.reports[reportId];check(row,'unknown evaluation report');
      const verdict=this._assess(state,row.report);check(row.eligible&&verdict.eligible,verdict.reasons.join('; ')||'report rejected');
      const from=state.active;state.active=row.report.candidate_id;
      state.history.push({action:'promote',from,to:state.active,report_id:reportId,at:new Date().toISOString()});return {state,result:state.versions[state.active]};
    });
  }
  rollback(id) {
    return this._transaction(state=>{
      check(state,'initialize store first');check(state.versions[id]&&state.history.some(h=>h.to===id),'rollback requires previously active version');
      check(id!==state.active,'version already active');const from=state.active;state.active=id;
      state.history.push({action:'rollback',from,to:id,at:new Date().toISOString()});return {state,result:state.versions[id]};
    });
  }
}
