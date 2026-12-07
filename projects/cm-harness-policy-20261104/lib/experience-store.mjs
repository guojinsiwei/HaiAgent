// The store preserves source traces and proposals separately from runtime hints.
// Origin labels attest a trusted runner; checks establish integrity, not authorship.
import fs from 'node:fs';
import path from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import {validateExperience,experienceId,configId,validateCollaborationConfig} from '../yz_source/src/collaboration-experience.mjs';
import {assess} from './registry.mjs';
import {validateExecutionPolicy} from '../yz_source/src/runtime-policy.mjs';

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
      v.policy_id===configId(v.experiences.map(validateExperience),v.execution_policy)&&typeof v.quarantined==='boolean'&&
      Array.isArray(v.training_tasks)&&v.training_tasks.every(text)&&Array.isArray(v.training_snapshots)&&v.training_snapshots.every(sha),
      'corrupt experience version');
    check(v.parent===null?v.generation===0&&v.experiences.length===0:
      s.versions[v.parent]&&v.generation===s.versions[v.parent].generation+1,'invalid ancestry');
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
function acceptedAt(snapshot,index) {
  const event=snapshot.events[index];
  if(acceptedEvent(event))return true;
  if(event?.type!=='collaboration_role_accepted')return false;
  const preceding=snapshot.events.slice(0,index).findLast(e=>e.type==='role_applied');
  return preceding?.step===event.step&&preceding.role===event.role&&['planner','monitor','converter'].includes(event.role);
}
function validateCitation(s,snapshot,metadata) {
  check(exact(s,['task_id','snapshot_sha256','evidence_ids','event_indices','outcome'])&&s.task_id===snapshot.taskId&&
    s.snapshot_sha256===metadata.snapshot_sha256&&Array.isArray(s.evidence_ids)&&s.evidence_ids.length<=16&&
    s.evidence_ids.every(id=>typeof id==='string'&&/^E\d+$/.test(id)&&snapshot.evidence?.[id])&&
    new Set(s.evidence_ids).size===s.evidence_ids.length&&Array.isArray(s.event_indices)&&s.event_indices.length>0&&
    s.event_indices.length<=32&&s.event_indices.every(i=>Number.isSafeInteger(i)&&i>=0&&snapshot.events[i])&&
    new Set(s.event_indices).size===s.event_indices.length&&['effective','ineffective','unknown'].includes(s.outcome),'invalid source citation');
  check(s.event_indices.some(i=>acceptedAt(snapshot,i)),'citation needs an accepted native role or action event');
  if(s.outcome!=='unknown') {
    check(s.evidence_ids.length>0,'semantic outcome needs executed evidence');
    for(const id of s.evidence_ids) {
      const row=snapshot.evidence[id];
      check(row.executed===true&&row.complete===true&&['success','unknown'].includes(row.receipt_status),'outcome requires complete executed evidence');
      const accepted=s.event_indices.filter(i=>acceptedAt(snapshot,i)).map(i=>snapshot.events[i]).filter(e=>e.role==='monitor');
      check(accepted.some(e=>(snapshot.feedback??[]).some(f=>f.role==='monitor'&&f.step===e.step&&
        f.latest_action?.evidence_id===id&&f.latest_action.outcome===s.outcome)),'outcome lacks accepted matching Monitor feedback');
    }
  }
  return structuredClone(s);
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
    ...(Object.hasOwn(p,'execution_policy')?{execution_policy:validateExecutionPolicy(p.execution_policy),policy_sources:p.policy_sources}:{})};
}
function learningInput(requestBytes,source,proposal) {
  const request=JSON.parse(requestBytes.toString('utf8'));
  const users=request.messages?.filter(row=>row.role==='user');
  check(Array.isArray(users)&&users.length===1&&typeof users[0].content==='string','analysis request needs one recorded user payload');
  const input=JSON.parse(users[0].content);
  check(input.source_sha256===source.meta.snapshot_sha256&&input.task?.taskId===source.snapshot.taskId&&
    Array.isArray(input.events)&&Array.isArray(input.evidence)&&Array.isArray(input.existing_experiences),'analysis request not bound to source task');
  const withoutMedia=value=>Array.isArray(value)?value.map(withoutMedia):object(value)?Object.fromEntries(
    Object.entries(value).filter(([k])=>!['dataUrl','data_url','base64','screenshot','images'].includes(k)).map(([k,v])=>[k,withoutMedia(v)])):value;
  check(input.events.every(row=>Number.isSafeInteger(row.index)&&row.index>=0&&source.snapshot.events[row.index]&&
    digest(row.value)===digest(withoutMedia(source.snapshot.events[row.index])))&&
    input.evidence.every(row=>source.snapshot.evidence?.[row.id]&&digest(row.value)===digest(withoutMedia(source.snapshot.evidence[row.id]))),
    'analysis trace differs from frozen source');
  const shownEvents=new Set(input.events.map(row=>row.index)),shownEvidence=new Set(input.evidence.map(row=>row.id));
  for(const citation of [...proposal.experiences.flatMap(experience=>experience.sources??[]),...(proposal.policy_sources??[])]) {
    check(citation.snapshot_sha256===input.source_sha256&&citation.event_indices.every(i=>shownEvents.has(i))&&
      citation.evidence_ids.every(id=>shownEvidence.has(id)),'citation was not supplied to analysis');
  }
  const existing=new Map(input.existing_experiences.map(row=>[validateExperience(row).id,row]));
  const pinned=new Map((source.snapshot.collaborationEvolution?.experiences??[]).map(row=>[row.id,row]));
  check(proposal.retire_ids.every(id=>existing.has(id)&&pinned.has(id)&&digest(existing.get(id))===digest(pinned.get(id))),
    'retired experience was not supplied from the source task');
  if(Object.hasOwn(proposal,'execution_policy'))check(Object.hasOwn(input,'existing_execution_policy')&&
    digest(input.existing_execution_policy)===digest(source.snapshot.collaborationEvolution?.execution_policy??null),
    'execution policy update requires the exact source-task policy in learning input');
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
  init(runtimeSha256) {
    check(sha(runtimeSha256),'runtime source SHA-256 required');
    return this._transaction(old=>{
      if(old){check(old.runtime_sha256===runtimeSha256,'runtime source already pinned');return {state:old,result:old};}
      const v={parent:null,generation:0,experiences:[],policy_id:configId([]),training_tasks:[],training_snapshots:[],quarantined:false};v.id=versionId(v);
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
    check(exact(input,['source_sha256','experiences','retire_ids','reason','analysis',...(updatingPolicy?['execution_policy','policy_sources']:[])])&&sha(input.source_sha256)&&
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
    return this._transaction(state=>{
      check(state,'initialize store first');const parent=state.versions[state.active],source=this._source(state,input.source_sha256);
      const sourceConfig=source.snapshot.collaborationEvolution;
      if(sourceConfig)check(sourceConfig.version_id===parent.policy_id,'stale task experience version; source retained for offline review');
      else check(parent.parent===null&&parent.experiences.length===0,'legacy source may bootstrap only the empty initial version');
      check(source.snapshot.events.some(acceptedEvent),'source has no accepted native role/action');
      const analysis={provenance:input.analysis.provenance,request_sha256:input.analysis.request_sha256,response_sha256:input.analysis.response_sha256};
      let artifactsVerified=false;
      if(input.analysis.request_path||input.analysis.response_path) {
        check(text(input.analysis.request_path)&&text(input.analysis.response_path),'both analysis artifact paths required');
        const request=fs.readFileSync(input.analysis.request_path),response=fs.readFileSync(input.analysis.response_path);
        check(hash(request)===analysis.request_sha256&&hash(response)===analysis.response_sha256,'analysis artifact hash mismatch');
        check(digest(comparableProposal(parseResponse(response)))===digest(comparableProposal(input)),'proposal differs from raw analysis response');
        learningInput(request,source,input);
        analysis.request_path=`analyses/${analysis.request_sha256}.request.json`;
        analysis.response_path=`analyses/${analysis.response_sha256}.response.txt`;
        this._preserve(analysis.request_path,request,analysis.request_sha256);this._preserve(analysis.response_path,response,analysis.response_sha256);artifactsVerified=true;
      }
      let quarantined=parent.quarantined||source.meta.provenance!=='production_snapshot'||analysis.provenance!=='real_model'||!artifactsVerified;
      const records=input.experiences.map(row=>{
        const record=runtimeRecord(row);check(Array.isArray(row.sources)&&row.sources.length>0&&row.sources.length<=32,'experience needs source citations');
        const sources=row.sources.map(c=>{const {snapshot,meta}=this._source(state,c.snapshot_sha256);
          quarantined ||= meta.provenance!=='production_snapshot';return validateCitation(c,snapshot,meta);});
        check(sources.some(c=>c.snapshot_sha256===input.source_sha256),'new experience must cite analyzed task');
        return {...record,sources};
      });
      const policySources=(input.policy_sources??[]).map(c=>{const {snapshot,meta}=this._source(state,c.snapshot_sha256);
        quarantined ||= meta.provenance!=='production_snapshot';return validateCitation(c,snapshot,meta);});
      if(updatingPolicy)check(policySources.some(c=>c.snapshot_sha256===input.source_sha256),'execution policy must cite analyzed task');
      const executionPolicy=updatingPolicy?validateExecutionPolicy(input.execution_policy):parent.execution_policy;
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
        ...(updatingPolicy?{execution_policy:executionPolicy,policy_sources:policySources}:{})};
      const proposalId=digest(proposal),existing=state.proposals[proposalId];
      if(existing)return {state,result:{...state.versions[existing.version_id],duplicate:true}};
      const policy_id=configId(experiences,executionPolicy);
      if(policy_id===parent.policy_id){state.proposals[proposalId]={id:proposalId,proposal,version_id:parent.id};return {state,result:{...parent,unchanged:true,proposal_quarantined:quarantined}};}
      // Every observed production task is selection data, even if it yielded no new rule.
      const allSources=Object.values(state.sources).filter(s=>s.provenance==='production_snapshot'||records.some(r=>r.sources.some(c=>c.snapshot_sha256===s.snapshot_sha256))||policySources.some(c=>c.snapshot_sha256===s.snapshot_sha256));
      const v={parent:parent.id,generation:parent.generation+1,experiences,policy_id,
        ...(executionPolicy===undefined?{}:{execution_policy:executionPolicy}),
        training_tasks:unique([...parent.training_tasks,...allSources.map(s=>s.task_id)]),
        training_snapshots:unique([...parent.training_snapshots,...allSources.map(s=>s.snapshot_sha256)]),quarantined,proposal_id:proposalId};
      v.id=versionId(v);state.versions[v.id]=v;state.proposals[proposalId]={id:proposalId,proposal,version_id:v.id};
      return {state,result:v};
    });
  }
  _assess(state,report) {
    const candidate=state.versions[report?.candidate_id];
    if(candidate?.quarantined)return {eligible:false,reasons:['synthetic or unattested learning candidate is quarantined']};
    try {
      if(candidate) {
        for(const id of candidate.training_snapshots)this._source(state,id);
        for(let version=candidate;version;version=state.versions[version.parent]) {
          const proposal=state.proposals[version.proposal_id]?.proposal;
          if(proposal)for(const key of ['request','response']) {
            const bytes=fs.readFileSync(path.join(this.directory,proposal.analysis[`${key}_path`]));
            check(hash(bytes)===proposal.analysis[`${key}_sha256`],'analysis artifact hash mismatch');
          }
        }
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
