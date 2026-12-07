// Persistent, finite policy search. Evidence files are verified for integrity and
// consistency; their origin still relies on the external evaluation runner.
import fs from 'node:fs';
import path from 'node:path';
import {createHash, randomUUID} from 'node:crypto';
import {BASE_POLICY, validatePolicy, policyId} from '../yz_source/src/harness-policy.mjs';
import {isMainVersion} from './behavior-coverage.mjs';
import {validateMainCoverage} from './main-coverage-proof.mjs';
import {workflowExecutionDigest} from './workflow-proposal.mjs';

const copy=structuredClone;
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).sort().join(',')===[...keys].sort().join(',');
const hash=x=>createHash('sha256').update(x).digest('hex');
const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const text=x=>typeof x==='string'&&x.trim().length>0;
const integer=x=>Number.isSafeInteger(x)&&x>=0;
const check=(ok,message)=>{if(!ok)throw Error('harness registry: '+message);};
const stable=x=>Array.isArray(x)?x.map(stable):object(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const digest=x=>hash(JSON.stringify(stable(x)));
const versionId=v=>digest(Object.fromEntries(Object.entries(v).filter(([k])=>k!=='id')));
const summaryKey=s=>digest([s.task_id,s.snapshot_sha256]);

function replaceAtomic(source,destination) {
  // Windows indexing/antivirus can briefly retain the destination handle. Keep
  // the old file intact throughout bounded retries; never unlink it as fallback.
  const waitBuffer=new Int32Array(new SharedArrayBuffer(4));
  for(let attempt=0;;attempt++) {
    try {fs.renameSync(source,destination);return;}
    catch(error) {
      if(process.platform!=='win32'||!['EPERM','EACCES','EBUSY'].includes(error.code)||attempt>=7)throw error;
      Atomics.wait(waitBuffer,0,0,5*2**attempt);
    }
  }
}

function validateSummary(s) {
  check(exact(s,['schema_version','task_id','snapshot_sha256','policy_id','signals','provenance'])&&
    s.schema_version===1&&text(s.task_id)&&sha(s.snapshot_sha256)&&sha(s.policy_id)&&
    ['production_snapshot','synthetic'].includes(s.provenance)&&
    exact(s.signals,['memory_failures','history_pressure'])&&Object.values(s.signals).every(integer),'invalid feedback summary');
}

function validateState(s) {
  check(object(s)&&s.schema_version===1&&sha(s.runtime_sha256)&&object(s.versions)&&
    object(s.summaries)&&object(s.reports)&&Array.isArray(s.history),'invalid registry state');
  for(const [id,v] of Object.entries(s.versions)) {
    check(exact(v,['id','parent','generation','policy','policy_id','training_tasks','training_snapshots'])&&
      id===v.id&&id===versionId(v)&&v.policy_id===policyId(validatePolicy(v.policy))&&integer(v.generation)&&
      Array.isArray(v.training_tasks)&&v.training_tasks.every(text)&&new Set(v.training_tasks).size===v.training_tasks.length&&
      Array.isArray(v.training_snapshots)&&v.training_snapshots.every(sha),'corrupt policy version');
    check(v.parent===null?v.generation===0&&v.policy_id===policyId(BASE_POLICY):
      s.versions[v.parent]&&v.generation===s.versions[v.parent].generation+1,'invalid policy ancestry');
  }
  check(Object.values(s.versions).filter(v=>v.parent===null).length===1&&s.versions[s.active],'invalid active version');
  for(const [id,summary] of Object.entries(s.summaries)) {
    validateSummary(summary);check(id===summaryKey(summary),'corrupt summary key');
  }
  for(const [id,row] of Object.entries(s.reports))check(object(row)&&id===digest(row.report)&&row.id===id&&
    typeof row.eligible==='boolean'&&Array.isArray(row.reasons),'corrupt evaluation record');
  check(s.history.length>0,'missing activation history');
  let previous=null;const activated=new Set();
  for(const [index,h] of s.history.entries()) {
    check(object(h)&&s.versions[h.to]&&h.from===previous,'broken activation history');
    if(index===0)check(h.action==='init'&&s.versions[h.to].parent===null,'invalid initial activation');
    else if(h.action==='promote') {
      const row=s.reports[h.report_id];
      check(row?.eligible===true&&row.report.candidate_id===h.to&&row.report.parent_id===h.from,
        'activation lacks an eligible matching report');
    } else check(h.action==='rollback'&&activated.has(h.to),'invalid rollback history');
    activated.add(h.to);previous=h.to;
  }
  check(previous===s.active,'active version differs from history');
  return s;
}

function artifact(root,descriptor,json=false) {
  check(exact(descriptor,['path','sha256'])&&text(descriptor.path)&&sha(descriptor.sha256),'invalid artifact descriptor');
  const filename=fs.realpathSync(path.resolve(root,descriptor.path)),relative=path.relative(root,filename);
  check(relative!==''&&!relative.startsWith('..'+path.sep)&&relative!=='..'&&!path.isAbsolute(relative),'artifact outside evidence root');
  check(fs.statSync(filename).isFile(),'artifact must be a file');
  const bytes=fs.readFileSync(filename);check(hash(bytes)===descriptor.sha256,'artifact hash mismatch');
  return json?JSON.parse(bytes.toString('utf8')):null;
}

// Bundle: frozen non-intervention input, actual request, raw response, gate JSON,
// and ledger JSON. The actual requests may differ under the candidate policy.
// Gate JSON: {producer,input_sha256,response_sha256,accepted,false_accept,quality_score}.
// Ledger JSON: {provenance,settled,calls,cost,model,config_sha256,screenshot_sha256,
//              input_sha256,request_sha256,response_sha256,runtime_sha256,policy_id}.
function bundle(root,b,policy,runtime,taskLevel) {
  check(exact(b,['input','request','response','gate','ledger']),'invalid evaluation bundle');
  artifact(root,b.input);artifact(root,b.request);artifact(root,b.response);
  const gate=artifact(root,b.gate,true),ledger=artifact(root,b.ledger,true);
  check(object(gate)&&gate.producer===(taskLevel?'production_task_gate':'production_gate')&&
    gate.input_sha256===b.input.sha256&&gate.response_sha256===b.response.sha256&&
    typeof gate.accepted==='boolean'&&typeof gate.false_accept==='boolean'&&
    Number.isFinite(gate.quality_score)&&gate.quality_score>=0&&gate.quality_score<=1,'invalid production gate evidence');
  check(object(ledger)&&ledger.provenance==='real_model'&&ledger.settled===true&&
    Number.isSafeInteger(ledger.calls)&&ledger.calls>0&&Number.isFinite(ledger.cost)&&ledger.cost>=0&&
    text(ledger.model)&&sha(ledger.config_sha256)&&sha(ledger.screenshot_sha256)&&
    ledger.input_sha256===b.input.sha256&&ledger.request_sha256===b.request.sha256&&
    ledger.response_sha256===b.response.sha256&&ledger.runtime_sha256===runtime&&ledger.policy_id===policy,
    'invalid or unsettled real-model ledger');
  if(taskLevel)check([0,1].includes(gate.quality_score)&&gate.quality_score===Number(gate.accepted&&!gate.false_accept),
    'task quality must match binary production task success');
  return {gate,ledger};
}

export function validWorkflowEvidence(value,boundary='before_solver') {
  if(boundary==='agent_main')return object(value)&&value.producer==='native_workflow_execution'&&value.boundary===boundary&&
    value.stopped_before_gui===true&&value.completed===true&&Array.isArray(value.operations)&&value.operations.length<=96&&
    value.operations.every(op=>object(op)&&(
      ['role','solver','capture_completion','failure_review','dispatch','finalize','recover'].includes(op.operation_type)&&
        Object.keys(op).every(k=>['operation_type','role','stage','mode','kind'].includes(k))||
      exact(op,['retrieve','for_role'])&&['planner','monitor'].includes(op.for_role)&&Array.isArray(op.retrieve)&&
        op.retrieve.length>0&&op.retrieve.length<=4&&op.retrieve.every(id=>typeof id==='string'&&/^E\d+$/.test(id))));
  return object(value)&&value.producer==='native_workflow_execution'&&value.boundary==='before_solver'&&
    value.stopped_before_gui===true&&value.completed===true&&Array.isArray(value.operations)&&value.operations.length<=24&&
    value.operations.every(op=>exact(op,['role'])?['planner','monitor','converter'].includes(op.role):
      exact(op,['retrieve','for_role'])&&['planner','monitor'].includes(op.for_role)&&Array.isArray(op.retrieve)&&
      op.retrieve.length>0&&op.retrieve.length<=4&&new Set(op.retrieve).size===op.retrieve.length&&
      op.retrieve.every(id=>typeof id==='string'&&/^E\d+$/.test(id)));
}

export function assess(state,report) {
  const reasons=[];
  try {
    check(object(report)&&report.schema_version===1&&report.provenance==='real_model','real-model evidence required');
    const v=state.versions[report.candidate_id],parent=state.versions[report.parent_id];
    check(v&&parent&&v.parent===parent.id&&parent.id===state.active,'stale or incompatible parent');
    check(report.runtime_sha256===state.runtime_sha256,'runtime source hash mismatch');
    check(Number.isFinite(report.cost_ratio_limit)&&report.cost_ratio_limit>=1&&report.cost_ratio_limit<=1.1,
      'explicit cost ratio limit in [1, 1.1] required');
    check(Array.isArray(report.local_cases)&&report.local_cases.length>=2&&
      report.local_cases.some(c=>c.kind==='normal')&&report.local_cases.some(c=>c.kind==='failure'),
      'normal and failure local cases required');
    check(Array.isArray(report.task_cases)&&report.task_cases.length>0,'held-out task-level evaluation required');
    check(text(report.evidence_root),'evidence root required');
    const root=fs.realpathSync(path.resolve(report.evidence_root)),ids=new Set(),trainingTasks=new Set(v.training_tasks);
    for(let ancestor=parent;ancestor;ancestor=state.versions[ancestor.parent])for(const task of ancestor.training_tasks)trainingTasks.add(task);
    const main=isMainVersion(v)||isMainVersion(parent);
    if(main) {
      const coverage=artifact(root,report.main_coverage,true),coverageRoot=path.dirname(fs.realpathSync(path.resolve(root,report.main_coverage.path)));
      validateMainCoverage({coverage,coverageRoot,baseline:parent,candidate:v,runtime_sha256:state.runtime_sha256});
      check(Array.isArray(coverage.cases)&&coverage.cases.length===report.local_cases.length&&
        coverage.cases.every(row=>report.local_cases.some(c=>c.case_id===row.case_id&&c.task_id===row.task_id&&c.kind===row.kind)),
        'behavior coverage suite differs from local evaluation');
      for(const row of coverage.cases)for(const side of ['baseline','candidate']) {
        const saved=row[side].preflight;
        const local=report.local_cases.find(c=>c.case_id===row.case_id);
        check(saved['input.json'].sha256===local[side].input.sha256,'behavior probe differs from paid frozen input');
      }
    }
    let improved=false,costA=0,costB=0,workflowCovered=false;
    for(const [taskLevel,cases] of [[false,report.local_cases],[true,report.task_cases]])for(const c of cases) {
      check(object(c)&&text(c.case_id)&&!ids.has(c.case_id)&&text(c.task_id)&&
        !trainingTasks.has(c.task_id),'duplicate case or task leaked from candidate training');
      ids.add(c.case_id);
      if(!taskLevel)check(['normal','failure'].includes(c.kind),'invalid local case kind');
      const a=bundle(root,c.baseline,parent.policy_id,state.runtime_sha256,taskLevel);
      const b=bundle(root,c.candidate,v.policy_id,state.runtime_sha256,taskLevel);
      if(main)for(const side of [c.baseline,c.candidate]) {
        const input=artifact(root,side.input,true);
        check((taskLevel?input.task?.id:input.task_id)===c.task_id,
          'main workflow paid input task differs from evaluation case');
      }
      if(v.execution_policy||parent.execution_policy)for(const side of [c.baseline,c.candidate])
        check(['execution_policy','workflow','main_workflow'].includes(artifact(root,side.input,true).intervention_scope),
          'execution-policy report lacks explicit frozen intervention scope');
      if(v.workflow||parent.workflow) {
        for(const side of [c.baseline,c.candidate])check(artifact(root,side.input,true).intervention_scope===(main?'main_workflow':'workflow'),
          'workflow report lacks explicit frozen intervention scope');
        if(!taskLevel) {
          for(const {gate} of [a,b])check(validWorkflowEvidence(gate.workflow,main?'agent_main':'before_solver'),
            'native bounded workflow execution evidence required');
          workflowCovered ||= digest(a.gate.workflow.operations)!==digest(b.gate.workflow.operations);
        }
      }
      check(c.baseline.input.sha256===c.candidate.input.sha256&&
        ['model','config_sha256','screenshot_sha256'].every(k=>a.ledger[k]===b.ledger[k]),'unmatched paired inputs/model/config/screenshots');
      check(!b.gate.false_accept,'candidate false acceptance');
      check(b.gate.quality_score>=a.gate.quality_score,'quality regression');
      if(!taskLevel&&c.kind==='normal')check(a.gate.accepted&&b.gate.accepted&&
        a.gate.quality_score===1&&b.gate.quality_score===1&&!a.gate.false_accept,'normal case gate regression or invalid control');
      if(taskLevel)check(!a.gate.accepted||b.gate.accepted,'task-level acceptance regression');
      improved ||= b.gate.quality_score>a.gate.quality_score;
      costA+=a.ledger.cost;costB+=b.ledger.cost;
    }
    check(workflowExecutionDigest(v.workflow??null)===workflowExecutionDigest(parent.workflow??null)||workflowCovered,'no actual workflow execution difference in held-out local cases');
    check(costB<=costA*report.cost_ratio_limit+1e-12,'candidate cost exceeds declared ratio');
    check(improved||(costA>0&&costB<=costA*0.99),'no strict quality improvement or at least 1% cost reduction');
  } catch(error) {reasons.push(error.message);}
  return {eligible:reasons.length===0,reasons};
}

export class PolicyRegistry {
  constructor(directory) {
    this.directory=path.resolve(directory);
    this.filename=path.join(this.directory,'registry.json');
    this.lock=path.join(this.directory,'.registry.lock');
  }
  read() {return copy(validateState(JSON.parse(fs.readFileSync(this.filename,'utf8'))));}
  _transaction(fn) {
    fs.mkdirSync(this.directory,{recursive:true});
    let lockFd;
    try {lockFd=fs.openSync(this.lock,'wx');}
    catch(error) {if(error.code==='EEXIST')throw Error('harness registry: locked; concurrent mutation or interrupted writer requires inspection');throw error;}
    const temporary=path.join(this.directory,`.registry-${randomUUID()}.tmp`);
    try {
      const old=fs.existsSync(this.filename)?this.read():null;
      const {state,result}=fn(old);validateState(state);
      const fd=fs.openSync(temporary,'wx');
      try {fs.writeFileSync(fd,JSON.stringify(state,null,2)+'\n');fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
      replaceAtomic(temporary,this.filename);
      return copy(result);
    } finally {
      if(fs.existsSync(temporary))fs.unlinkSync(temporary);
      fs.closeSync(lockFd);fs.unlinkSync(this.lock);
    }
  }
  init(runtimeSha256) {
    check(sha(runtimeSha256),'runtime source SHA-256 required');
    return this._transaction(old=>{
      if(old){check(old.runtime_sha256===runtimeSha256,'registry runtime source is already pinned');return {state:old,result:old};}
      const v={parent:null,generation:0,policy:validatePolicy(BASE_POLICY),policy_id:policyId(BASE_POLICY),training_tasks:[],training_snapshots:[]};
      v.id=versionId(v);
      const state={schema_version:1,runtime_sha256:runtimeSha256,active:v.id,versions:{[v.id]:v},summaries:{},reports:{},
        history:[{action:'init',from:null,to:v.id,at:new Date().toISOString()}]};
      return {state,result:state};
    });
  }
  ingest(summary) {
    validateSummary(summary);
    return this._transaction(state=>{
      check(state,'initialize registry first');
      check(summary.policy_id===state.versions[state.active].policy_id,'feedback policy differs from active version');
      const id=summaryKey(summary),existing=state.summaries[id];
      if(existing)check(digest(existing)===digest(summary),'same snapshot has conflicting summary');
      else state.summaries[id]=copy(summary);
      return {state,result:{id,duplicate:!!existing}};
    });
  }
  propose() {
    return this._transaction(state=>{
      check(state,'initialize registry first');
      const parent=state.versions[state.active];
      const summaries=Object.values(state.summaries).filter(s=>s.provenance==='production_snapshot'&&s.policy_id===parent.policy_id);
      const tasks=signal=>new Set(summaries.filter(s=>s.signals[signal]>0).map(s=>s.task_id));
      const memory=parent.policy.memory==='native'&&tasks('memory_failures').size>=2;
      const information=parent.policy.information==='native'&&tasks('history_pressure').size>=2;
      const options=[];
      if(memory)options.push({...parent.policy,memory:'condition_relevance'});
      if(information)options.push({...parent.policy,information:'route_relevance'});
      if(memory&&information)options.push({...parent.policy,memory:'condition_relevance',information:'route_relevance'});
      const result=[];
      for(const policy of options) {
        const pid=policyId(policy),existing=Object.values(state.versions).find(v=>v.parent===parent.id&&v.policy_id===pid);
        if(existing){result.push(existing);continue;}
        // All observed production tasks are selection data, including those that
        // did not fire a proposal signal. Carry ancestry forward for held-out checks.
        const sources=Object.values(state.summaries).filter(s=>s.provenance==='production_snapshot');
        const v={parent:parent.id,generation:parent.generation+1,policy:validatePolicy(policy),policy_id:pid,
          training_tasks:[...new Set([...parent.training_tasks,...sources.map(s=>s.task_id)])].sort(),
          training_snapshots:[...new Set([...parent.training_snapshots,...sources.map(s=>s.snapshot_sha256)])].sort()};
        v.id=versionId(v);state.versions[v.id]=v;result.push(v);
      }
      return {state,result};
    });
  }
  evaluate(report) {
    check(object(report),'evaluation report required');
    return this._transaction(state=>{
      check(state,'initialize registry first');
      const id=digest(report),verdict=assess(state,report);
      // Keep the original report and verdict immutable. Revalidation happens on promotion.
      if(!state.reports[id])state.reports[id]={id,report:copy(report),...verdict};
      return {state,result:{id,...verdict}};
    });
  }
  promote(reportId) {
    return this._transaction(state=>{
      check(state,'initialize registry first');
      const row=state.reports[reportId];check(row,'unknown evaluation report');
      const verdict=assess(state,row.report);check(row.eligible&&verdict.eligible,verdict.reasons.join('; ')||'report was rejected');
      const from=state.active;state.active=row.report.candidate_id;
      state.history.push({action:'promote',from,to:state.active,report_id:reportId,at:new Date().toISOString()});
      return {state,result:state.versions[state.active]};
    });
  }
  rollback(versionId) {
    return this._transaction(state=>{
      check(state,'initialize registry first');
      check(state.versions[versionId]&&state.history.some(h=>h.to===versionId),'rollback requires a previously active version');
      check(versionId!==state.active,'version is already active');
      const from=state.active;state.active=versionId;
      state.history.push({action:'rollback',from,to:versionId,at:new Date().toISOString()});
      return {state,result:state.versions[versionId]};
    });
  }
}
