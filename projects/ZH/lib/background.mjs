import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {createHash,randomUUID} from 'node:crypto';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {ExperienceStore} from './experience-store.mjs';
import {sourceLock} from './source-lock.mjs';
import {probeCoverage,evaluationVersion} from './coverage.mjs';
import {validWorkflowEvidence} from './registry.mjs';
import {isMainVersion} from './behavior-coverage.mjs';
import {workflowExecutionDigest} from './workflow-proposal.mjs';

const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const digest=x=>hash(JSON.stringify(stable(x)));
const check=(ok,message)=>{if(!ok)throw Error('background: '+message);};
const read=file=>JSON.parse(fs.readFileSync(file,'utf8'));
const positive=x=>Number.isFinite(x)&&x>0;
const integer=x=>Number.isSafeInteger(x)&&x>0;
const text=x=>typeof x==='string'&&x.trim().length>0;
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const terminals=new Set(['promoted','rejected','failed','indeterminate','stale','blocked_budget','blocked_coverage']);

export function validateBackgroundConfig(input) {
  check(input&&input.schema_version===1,'configuration schema_version=1 required');
  const keys=['schema_version','registry','workspace','python','node','suite','budget_cny','per_case_budget_cny','max_jobs','poll_seconds','case_timeout_seconds','cost_ratio_limit','allow_live'];
  check(Object.keys(input).every(k=>keys.includes(k))&&keys.every(k=>Object.hasOwn(input,k)),'unexpected or missing configuration fields');
  for(const k of ['registry','workspace','suite'])check(text(input[k])&&path.isAbsolute(input[k]),`${k} must be absolute`);
  for(const k of ['python','node'])check(text(input[k]),`${k} executable required`);
  check(positive(input.budget_cny)&&positive(input.per_case_budget_cny)&&input.per_case_budget_cny<=input.budget_cny,'explicit positive total and per-arm budget required');
  check(integer(input.max_jobs)&&positive(input.poll_seconds)&&input.poll_seconds<=60&&positive(input.case_timeout_seconds),'invalid worker bounds');
  check(Number.isFinite(input.cost_ratio_limit)&&input.cost_ratio_limit>=1&&input.cost_ratio_limit<=1.1,'cost ratio must be in [1,1.1]');
  check(typeof input.allow_live==='boolean','allow_live must be boolean');
  return {...input,registry:path.resolve(input.registry),workspace:path.resolve(input.workspace),suite:path.resolve(input.suite)};
}
function writeAtomic(filename,value) {
  fs.mkdirSync(path.dirname(filename),{recursive:true});const temporary=filename+'.'+randomUUID()+'.tmp';
  const fd=fs.openSync(temporary,'wx');try{fs.writeFileSync(fd,JSON.stringify(value,null,2)+'\n');fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
  try {for(let n=0;;n++)try{fs.renameSync(temporary,filename);break;}catch(error){
    if(process.platform!=='win32'||!['EPERM','EACCES','EBUSY'].includes(error.code)||n>=7)throw error;
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,5*2**n);
  }}finally{if(fs.existsSync(temporary))fs.unlinkSync(temporary);}
}
function alive(pid) {try{process.kill(pid,0);return true;}catch(error){return error.code!=='ESRCH';}}
function suiteCases(suite) {
  check(suite?.schema_version===1&&Array.isArray(suite.local_cases)&&Array.isArray(suite.task_cases)&&suite.task_cases.length>0,'local and task evaluation suite required');
  check(suite.local_cases.some(c=>c.kind==='normal')&&suite.local_cases.some(c=>c.kind==='failure'),'normal and failure local cases required');
  const cases=[...suite.local_cases.map(c=>({case:c,task_level:false})),...suite.task_cases.map(c=>({case:c,task_level:true}))];
  const ids=new Set();for(const row of cases){const c=row.case;
    check(c&&text(c.case_id)&&text(c.task_id)&&!ids.has(c.case_id),'unique case_id and task_id required');ids.add(c.case_id);
    check(['collaboration','execution_policy','workflow','main_workflow'].includes(c.intervention_scope??'collaboration'),'unknown intervention scope');
    if(!row.task_level)check(['normal','failure'].includes(c.kind),'invalid local case kind');
  }return cases;
}
function inputManifest(suite,base) {
  const files=new Map();
  function add(filename) {
    const absolute=path.resolve(base,filename),real=fs.realpathSync(absolute),stat=fs.statSync(real);
    if(stat.isDirectory())for(const e of fs.readdirSync(real,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name))) {
      if(e.name==='__pycache__')continue;check(!e.isSymbolicLink(),'symlink in evaluation fixture');add(path.join(real,e.name));
    }else{check(stat.isFile(),'invalid evaluation input');files.set(real,{path:real,sha256:hash(fs.readFileSync(real))});}
  }
  for(const {case:c} of suiteCases(suite))for(const field of ['fixture_dir','task_file','config_file'])if(c[field])add(c[field]);
  return [...files.values()].sort((a,b)=>a.path.localeCompare(b.path));
}
function validateInputs(manifest) {for(const file of manifest)check(hash(fs.readFileSync(file.path))===file.sha256,'frozen evaluation input changed: '+file.path);}
function descriptor(file,root) {return {path:path.relative(root,file).replaceAll('\\','/'),sha256:hash(fs.readFileSync(file))};}
function bundleAt(directory,jobRoot) {
  const bundle=read(path.join(directory,'bundle.json')),result={};
  check(Object.keys(bundle).sort().join(',')==='gate,input,ledger,request,response','invalid runner bundle');
  for(const [key,item] of Object.entries(bundle)) {
    check(item&&text(item.path)&&typeof item.sha256==='string','invalid bundle descriptor');
    const filename=fs.realpathSync(path.resolve(directory,item.path)),relative=path.relative(fs.realpathSync(directory),filename);
    check(relative!==''&&relative!=='..'&&!relative.startsWith('..'+path.sep)&&!path.isAbsolute(relative),'runner artifact outside arm directory');
    check(hash(fs.readFileSync(filename))===item.sha256,'runner artifact hash mismatch');result[key]=descriptor(filename,jobRoot);
  }return result;
}

export async function executeEvaluationArm(requestFile,config) {
  const dir=path.dirname(requestFile),stdout=fs.openSync(path.join(dir,'runner.stdout.log'),'a'),stderr=fs.openSync(path.join(dir,'runner.stderr.log'),'a');
  try {return await new Promise(resolve=>{
    let ended=false,timedOut=false,child;
    const finish=value=>{if(!ended){ended=true;clearTimeout(timer);resolve(value);}};
    try {child=spawn(config.python,[path.join(ROOT,'yz_source/python/evaluation_runner.py'),'--request',requestFile],
      {shell:false,windowsHide:true,detached:process.platform!=='win32',stdio:['ignore',stdout,stderr]});}
    catch(error){resolve({exit_code:null,error:error.message,not_started:true});return;}
    const timer=setTimeout(()=>{timedOut=true;
      if(process.platform==='win32') {
        const killer=spawn('taskkill.exe',['/PID',String(child.pid),'/T','/F'],{shell:false,windowsHide:true,stdio:'ignore'});
        killer.on('error',()=>{try{child.kill('SIGKILL');}catch{}});
      }else {try{process.kill(-child.pid,'SIGKILL');}catch{try{child.kill('SIGKILL');}catch{}}}
      // Do not release the lock or schedule another arm until the original child exits.
    },config.case_timeout_seconds*1000);
    child.once('error',error=>finish({exit_code:null,error:error.message,not_started:!child.pid}));
    child.once('close',code=>finish({exit_code:code,timed_out:timedOut}));
  });}finally{fs.closeSync(stdout);fs.closeSync(stderr);}
}

export class BackgroundWorker {
  constructor(config,{executeArm=executeEvaluationArm}={}) {
    this.config=validateBackgroundConfig(config);this.executeArm=executeArm;this.root=ROOT;
    this.store=new ExperienceStore(this.config.registry);this.workspace=this.config.workspace;
    this.filename=path.join(this.workspace,'background-state.json');this.lock=path.join(this.workspace,'.worker.lock');
    this.ready=path.join(this.workspace,'worker-ready.json');this.stopFile=path.join(this.workspace,'stop-request.json');
    this.stopping=false;this.owner=null;
  }
  status(){return fs.existsSync(this.filename)?read(this.filename):null;}
  save(){writeAtomic(this.filename,this.state);}
  stopped(){return this.stopping||fs.existsSync(this.stopFile);}
  acquire() {
    fs.mkdirSync(this.workspace,{recursive:true});
    const owner={pid:process.pid,hostname:os.hostname(),token:randomUUID(),started:new Date().toISOString()};
    for(let attempt=0;attempt<2;attempt++) {
      try {const fd=fs.openSync(this.lock,'wx');try{fs.writeFileSync(fd,JSON.stringify(owner));fs.fsyncSync(fd);}finally{fs.closeSync(fd);}this.owner=owner;return;}
      catch(error){if(error.code!=='EEXIST')throw error;
        const guard=this.lock+'.recovery';let guardFd;
        try{guardFd=fs.openSync(guard,'wx');}catch(e){if(e.code==='EEXIST')throw Error('background: lock recovery already in progress; interrupted recovery guard requires inspection');throw e;}
        try {
          fs.writeFileSync(guardFd,JSON.stringify(owner));fs.fsyncSync(guardFd);
          if(!fs.existsSync(this.lock))continue;
          const oldText=fs.readFileSync(this.lock,'utf8'),old=JSON.parse(oldText);
          check(old.hostname===os.hostname()&&Number.isSafeInteger(old.pid)&&old.pid>0&&!alive(old.pid),'another worker is alive or lock owner cannot be verified');
          check(fs.readFileSync(this.lock,'utf8')===oldText,'lock owner changed during recovery');fs.unlinkSync(this.lock);
          // Reacquire while holding the recovery guard, so a second recovery cannot delete a fresh lock.
          try{const fd=fs.openSync(this.lock,'wx');try{fs.writeFileSync(fd,JSON.stringify(owner));fs.fsyncSync(fd);}finally{fs.closeSync(fd);}this.owner=owner;return;}
          catch(e){if(e.code!=='EEXIST')throw e;}
        }finally{fs.closeSync(guardFd);fs.unlinkSync(guard);}
      }
    }throw Error('background: lock contention');
  }
  release() {
    if(!this.owner)return;
    try {if(fs.existsSync(this.ready)&&read(this.ready).token===this.owner.token)fs.unlinkSync(this.ready);
      if(fs.existsSync(this.lock)&&read(this.lock).token===this.owner.token)fs.unlinkSync(this.lock);
    }finally{this.owner=null;}
  }
  recoverCompleted(attempt,job,registry) {
    const dir=path.join(this.workspace,'jobs',job.id),requestFile=path.join(attempt.output_dir,'runner-request.json');
    check(hash(fs.readFileSync(requestFile))===attempt.request_sha256,'recovered request changed');
    const request=read(requestFile),version=registry.versions[attempt.arm==='baseline'?job.parent_id:job.candidate_id];
    check(request.output_dir===attempt.output_dir&&request.case.case_id===attempt.case_id&&request.arm===attempt.arm&&
      request.runtime_sha256===this.state.runtime_sha256&&digest(request.version)===digest(evaluationVersion(version))&&
      request.budget_cny===attempt.reserved_cny,'recovered request identity mismatch');
    const accounting=read(path.join(attempt.output_dir,'accounting.json')),bundle=bundleAt(attempt.output_dir,dir);
    check(accounting.settled===true&&Number.isFinite(accounting.cost)&&accounting.cost>=0&&accounting.cost<=attempt.reserved_cny&&
      Number.isSafeInteger(accounting.calls)&&accounting.calls>0,'incomplete recovered accounting');
    const ledger=read(path.join(dir,bundle.ledger.path));
    check(ledger.provenance==='real_model'&&ledger.settled===true&&ledger.cost===accounting.cost&&ledger.calls===accounting.calls&&
      ledger.runtime_sha256===this.state.runtime_sha256&&ledger.policy_id===version.policy_id&&ledger.input_sha256===bundle.input.sha256&&
      ledger.request_sha256===bundle.request.sha256&&ledger.response_sha256===bundle.response.sha256,'recovered ledger mismatch');
    attempt.status='settled';attempt.cost_cny=accounting.cost;attempt.calls=accounting.calls;attempt.bundle=bundle;attempt.recovered_complete=true;
    this.state.reserved_cny=Math.max(0,this.state.reserved_cny-attempt.reserved_cny);this.state.spent_cny+=accounting.cost;
    job.status='queued';job.reason='Recovered complete evaluation artifacts without replay';
  }
  initialize() {
    const state=this.store.read(),runtime=sourceLock(this.root).sha256;
    check(state.runtime_sha256===runtime,'runtime differs from registry source pin');
    const suiteBytes=fs.readFileSync(this.config.suite),suite=JSON.parse(suiteBytes);suiteCases(suite);
    const pin={config_sha256:digest(this.config),runtime_sha256:runtime,suite_sha256:hash(suiteBytes)};
    if(fs.existsSync(this.filename)) {
      this.state=this.status();check(this.state.schema_version===1&&Object.entries(pin).every(([k,v])=>this.state[k]===v),'worker configuration, suite or runtime changed; use a new reviewed workspace');
      check(this.state.jobs&&typeof this.state.jobs==='object'&&!Array.isArray(this.state.jobs)&&
        Number.isFinite(this.state.spent_cny)&&this.state.spent_cny>=0&&Number.isFinite(this.state.reserved_cny)&&this.state.reserved_cny>=0,'corrupt accounting state');
      let spent=0,reserved=0;
      for(const job of Object.values(this.state.jobs)) {
        check(Array.isArray(job.attempts),'corrupt attempt list');
        for(const a of job.attempts) {
          check(['running','settled','indeterminate'].includes(a.status)&&positive(a.reserved_cny),'corrupt attempt accounting');
          if(a.status==='settled'){check(Number.isFinite(a.cost_cny)&&a.cost_cny>=0&&a.cost_cny<=a.reserved_cny+1e-10,'corrupt settled charge');spent+=a.cost_cny;}
          else reserved+=a.reserved_cny;
        }
      }
      check(Math.abs(spent-this.state.spent_cny)<1e-8&&Math.abs(reserved-this.state.reserved_cny)<1e-8&&spent+reserved<=this.config.budget_cny+1e-8,'accounting totals differ from durable attempts');
      for(const job of Object.values(this.state.jobs)) {
        const uncertain=job.attempts.find(a=>a.status==='running');
        if(uncertain) {
          try{this.recoverCompleted(uncertain,job,state);}
          catch{uncertain.status='indeterminate';job.status='indeterminate';job.reason='Worker interrupted with an unsettled arm; reserved funds retained, no replay';this.state.requires_reconciliation=true;}
        }
        if(job.attempts.some(a=>a.status==='indeterminate'))this.state.requires_reconciliation=true;
      }
    }else this.state={schema_version:1,...pin,created:new Date().toISOString(),jobs:{},spent_cny:0,reserved_cny:0,requires_reconciliation:false};
    this.suite=suite;this.manifest=inputManifest(suite,path.dirname(this.config.suite));
    if(!this.state.input_manifest)this.state.input_manifest=this.manifest;
    check(digest(this.manifest)===digest(this.state.input_manifest),'evaluation inputs changed since initial preparation');
    this.save();writeAtomic(this.ready,{...this.owner,runtime_sha256:runtime,workspace:this.workspace});
  }
  checkPins() {
    check(sourceLock(this.root).sha256===this.state.runtime_sha256,'runtime source changed');
    check(hash(fs.readFileSync(this.config.suite))===this.state.suite_sha256,'suite changed');
    validateInputs(this.state.input_manifest);
  }
  discover() {
    const registry=this.store.read();
    for(const job of Object.values(this.state.jobs))if(!terminals.has(job.status)&&job.parent_id!==registry.active) {
      if(registry.history.some(h=>h.action==='promote'&&h.to===job.candidate_id&&h.report_id===job.report_id))job.status='promoted';
      else{job.status='stale';job.reason='Active parent changed';}
    }
    for(const version of Object.values(registry.versions)) {
      if(version.quarantined||!version.parent||version.parent!==registry.active||version.id===registry.active)continue;
      const id=digest([version.id,this.state.suite_sha256,this.state.runtime_sha256]);if(this.state.jobs[id])continue;
      if(Object.keys(this.state.jobs).length>=this.config.max_jobs)break;
      const train=new Set(version.training_tasks);
      for(let p=registry.versions[version.parent];p;p=registry.versions[p.parent])for(const task of p.training_tasks)train.add(task);
      const leak=suiteCases(this.suite).find(row=>train.has(row.case.task_id));
      const parent=registry.versions[version.parent];
      const main=isMainVersion(version)||isMainVersion(parent);
      const workflowScope=(version.workflow||parent.workflow)&&suiteCases(this.suite).some(row=>row.case.intervention_scope!==(main?'main_workflow':'workflow'));
      const policyScope=workflowScope||((version.execution_policy||parent.execution_policy)&&
        suiteCases(this.suite).some(row=>!['execution_policy','workflow','main_workflow'].includes(row.case.intervention_scope)));
      this.state.jobs[id]={id,candidate_id:version.id,parent_id:version.parent,created:new Date().toISOString(),
        workflow_changed:workflowExecutionDigest(version.workflow??null)!==workflowExecutionDigest(parent.workflow??null),
        status:leak?'rejected':policyScope?'blocked_coverage':'queued',reason:leak?'Training task appears in evaluation suite: '+leak.case.task_id:
          policyScope?(workflowScope?'Workflow evaluation requires explicit intervention_scope on every case':'Execution-policy evaluation requires explicit intervention_scope on every case'):null,attempts:[]};
      const dir=path.join(this.workspace,'jobs',id);fs.mkdirSync(dir,{recursive:true});writeAtomic(path.join(dir,'suite.json'),this.suite);
      writeAtomic(path.join(dir,'input-manifest.json'),this.state.input_manifest);
    }this.save();
  }
  localPairsPass(job,dir) {
    let complete=true,workflowChanged=false;
    for(const [index,row] of suiteCases(this.suite).entries())if(!row.task_level) {
      const pair=['baseline','candidate'].map(side=>job.attempts.find(a=>a.key===`${index}-${side}`&&a.status==='settled'));
      if(!pair.every(a=>a?.bundle)){complete=false;continue;}
      const [a,b]=pair.map(x=>read(path.join(dir,x.bundle.gate.path)));
      for(const gate of [a,b])check(gate.producer==='production_gate'&&typeof gate.accepted==='boolean'&&typeof gate.false_accept==='boolean'&&Number.isFinite(gate.quality_score)&&gate.quality_score>=0&&gate.quality_score<=1,'invalid local production gate');
      if(['workflow','main_workflow'].includes(row.case.intervention_scope)) {
        if([a,b].some(gate=>!validWorkflowEvidence(gate.workflow,row.case.intervention_scope==='main_workflow'?'agent_main':'before_solver'))) {
          job.status='rejected';job.reason='Local workflow did not complete through the native bounded host; task interaction was not launched';this.save();return false;
        }
        workflowChanged ||= digest(a.workflow.operations)!==digest(b.workflow.operations);
      }
      if(b.false_accept||b.quality_score<a.quality_score||row.case.kind==='normal'&&(!a.accepted||!b.accepted||a.false_accept||a.quality_score!==1||b.quality_score!==1)) {
        job.status='rejected';job.reason='Local pair failed quality/normal-control gate; task interaction was not launched';this.save();return false;
      }
    }
    if(complete&&job.workflow_changed&&!workflowChanged) {
      job.status='blocked_coverage';job.reason='Local model runs did not expose an actual workflow operation difference; task interaction was not launched';this.save();return false;
    }
    return true;
  }
  async coveragePass(job,dir,registry) {
    const output=path.join(dir,'coverage');
    const report=await probeCoverage({baseline:registry.versions[job.parent_id],candidate:registry.versions[job.candidate_id],
      runtime_sha256:this.state.runtime_sha256,suite_sha256:this.state.suite_sha256,input_manifest:this.state.input_manifest,
      local_cases:this.suite.local_cases,base_dir:path.dirname(this.config.suite),node:this.config.node,python:this.config.python,output_dir:output,
      timeout_ms:Math.min(30000,this.config.case_timeout_seconds*1000)});
    this.checkPins();
    job.coverage={...descriptor(path.join(output,'coverage.json'),dir),covered:report.covered,reason_code:report.reason_code};
    if(!report.covered){job.status='blocked_coverage';job.reason=report.reason_code==='behavior_coverage_rejected'
      ?'Behavior coverage rejected before paid evaluation: '+report.behavior_coverage.reasons.join(', '):report.reason_code==='suite_does_not_expose_candidate_change'
      ?'Frozen local suite does not expose a semantic candidate change; candidate quality is unmeasured, no paid evaluation launched'
      :'Frozen local coverage could not be verified; no paid evaluation launched';}
    this.save();return report.covered;
  }
  checkCoverage(job,dir) {
    check(job.coverage?.covered===true,'candidate coverage required');
    const file=path.join(dir,job.coverage.path);check(hash(fs.readFileSync(file))===job.coverage.sha256,'coverage report changed');
    const report=read(file);
    for(const row of report.cases)for(const arm of ['baseline','candidate']) {
      const artifact=row[arm].context;
      check(hash(fs.readFileSync(path.join(path.dirname(file),artifact.path)))===artifact.sha256,'coverage context changed');
      for(const artifact of Object.values(row[arm].preflight))check(hash(fs.readFileSync(path.join(path.dirname(file),artifact.path)))===artifact.sha256,'coverage preflight artifact changed');
    }
  }
  async process(job) {
    const dir=path.join(this.workspace,'jobs',job.id);this.checkPins();
    let registry=this.store.read();
    if(registry.active!==job.parent_id) {job.status='stale';this.save();return;}
    // Resume must apply the same local fail-fast gate even when both arms were
    // recovered as complete and will be skipped by the launch loop below.
    if(!this.localPairsPass(job,dir))return;
    if(!this.config.allow_live){job.status='failed';job.reason='allow_live=false; no evaluation process launched';this.save();return;}
    // The free probe runs through the actual frozen controller before reserving
    // money, including on resume. It never modifies signals or forces retrieval.
    if(!await this.coveragePass(job,dir,registry))return;
    const rows=suiteCases(this.suite);
    for(const [index,row] of rows.entries())for(const arm of index%2?['candidate','baseline']:['baseline','candidate']) {
      if(this.stopped()){job.status='queued';this.save();return;}
      const key=`${index}-${arm}`;if(job.attempts.some(a=>a.key===key&&a.status==='settled'))continue;
      this.checkPins();this.checkCoverage(job,dir);if(this.store.read().active!==job.parent_id){job.status='stale';this.save();return;}
      const reservation=this.config.per_case_budget_cny;
      if(this.state.spent_cny+this.state.reserved_cny+reservation>this.config.budget_cny+1e-10){job.status='blocked_budget';job.reason='Insufficient remaining evaluation budget';this.save();return;}
      const version=registry.versions[arm==='baseline'?job.parent_id:job.candidate_id];
      const output=path.join(dir,key);
      if(fs.existsSync(output)) {
        // This directory can survive a crash before the durable reservation. A process
        // starts only after saving the attempt, so a lone request is provably prelaunch.
        check(!job.attempts.some(a=>a.key===key)&&fs.readdirSync(output).every(name=>name==='runner-request.json'),
          'orphan arm directory contains possible execution evidence; manual reconciliation required');
      }else fs.mkdirSync(output,{recursive:false});
      const request={schema_version:1,case:row.case,task_level:row.task_level,arm,
        version:evaluationVersion(version),runtime_sha256:this.state.runtime_sha256,
        output_dir:output,budget_cny:reservation,allow_live:this.config.allow_live,node:this.config.node,base_dir:path.dirname(this.config.suite)};
      if(isMainVersion(version)) {
        request.parent_version=evaluationVersion(registry.versions[job.parent_id]);
        request.main_coverage={path:path.join(dir,job.coverage.path),sha256:job.coverage.sha256};
      }
      const requestFile=path.join(output,'runner-request.json');writeAtomic(requestFile,request);
      const attempt={key,arm,case_id:row.case.case_id,task_level:row.task_level,status:'running',reserved_cny:reservation,request_sha256:hash(fs.readFileSync(requestFile)),output_dir:output};
      job.attempts.push(attempt);job.status='running';this.state.reserved_cny+=reservation;this.save();
      let execution;try{execution=await this.executeArm(requestFile,this.config);}catch(error){execution={exit_code:null,error:error.message};}
      attempt.execution=execution;
      try {
        const account=read(path.join(output,'accounting.json'));
        check(account.settled===true&&Number.isFinite(account.cost)&&account.cost>=0&&account.cost<=reservation+1e-10&&Number.isSafeInteger(account.calls)&&account.calls>=0,'unsettled or invalid accounting');
        let bundle;
        if(execution.exit_code===0&&!execution.timed_out) {
          bundle=bundleAt(output,dir);
          const ledger=read(path.join(dir,bundle.ledger.path));
          check(ledger.cost===account.cost&&ledger.calls===account.calls&&ledger.settled===true,'bundle accounting differs from settled ledger');
        }
        // Release a successful process's reservation only after its independent
        // bundle ledger agrees; contradictory totals remain fully reserved.
        attempt.cost_cny=account.cost;attempt.calls=account.calls;attempt.status='settled';
        this.state.reserved_cny=Math.max(0,this.state.reserved_cny-reservation);this.state.spent_cny+=account.cost;
        if(execution.exit_code!==0||execution.timed_out)throw Error('Evaluation process did not finish successfully');
        attempt.bundle=bundle;
      }catch(error) {
        if(attempt.status==='running'){attempt.status='indeterminate';job.status='indeterminate';this.state.requires_reconciliation=true;}
        else job.status='failed';job.reason=error.message;this.save();return;
      }this.save();
      if(!row.task_level&&!this.localPairsPass(job,dir))return;
    }
    if(this.stopped()){job.status='queued';this.save();return;}
    this.checkPins();this.checkCoverage(job,dir);registry=this.store.read();
    if(registry.active!==job.parent_id){job.status='stale';this.save();return;}
    const report={schema_version:1,provenance:'real_model',candidate_id:job.candidate_id,parent_id:job.parent_id,
      runtime_sha256:this.state.runtime_sha256,evidence_root:dir,cost_ratio_limit:this.config.cost_ratio_limit,local_cases:[],task_cases:[]};
    if(isMainVersion(registry.versions[job.candidate_id])||isMainVersion(registry.versions[job.parent_id]))
      report.main_coverage=descriptor(path.join(dir,'coverage','coverage.json'),dir);
    for(const [index,row] of rows.entries()) {
      const value={case_id:row.case.case_id,task_id:row.case.task_id,...(!row.task_level?{kind:row.case.kind}:{}),
        baseline:job.attempts.find(a=>a.key===`${index}-baseline`).bundle,candidate:job.attempts.find(a=>a.key===`${index}-candidate`).bundle};
      report[row.task_level?'task_cases':'local_cases'].push(value);
    }
    const reportFile=path.join(dir,'report.json');writeAtomic(reportFile,report);job.status='evaluating';job.report_sha256=hash(fs.readFileSync(reportFile));this.save();
    const verdict=this.store.evaluate(report);job.report_id=verdict.id;job.verdict=verdict;this.save();
    if(!verdict.eligible){job.status='rejected';job.reason=verdict.reasons.join('; ');this.save();return;}
    try{this.checkPins();this.store.promote(verdict.id);job.status='promoted';job.promoted=new Date().toISOString();}
    catch(error){job.status=this.store.read().active!==job.parent_id?'stale':'failed';job.reason=error.message;}
    this.save();
  }
  async cycle() {
    this.checkPins();this.discover();
    for(const job of Object.values(this.state.jobs)) {
      if(this.stopped()||this.state.requires_reconciliation)break;
      if(['queued','running','evaluating'].includes(job.status)) {
        try{await this.process(job);}catch(error){job.status='failed';job.reason=error.message;this.save();}
      }
    }return structuredClone(this.state);
  }
  async runOnce() {this.acquire();try{this.initialize();return await this.cycle();}finally{this.release();}}
  async serve() {
    this.acquire();const stop=()=>{this.stopping=true;};process.once('SIGINT',stop);process.once('SIGTERM',stop);
    try{this.initialize();while(!this.stopped()){await this.cycle();let until=Date.now()+this.config.poll_seconds*1000;
      while(!this.stopped()&&Date.now()<until)await pause(Math.min(500,until-Date.now()));}return structuredClone(this.state);
    }finally{process.removeListener('SIGINT',stop);process.removeListener('SIGTERM',stop);this.release();}
  }
}
