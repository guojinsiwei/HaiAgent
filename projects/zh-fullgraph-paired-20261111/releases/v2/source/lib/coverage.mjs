// This probe uses the same frozen controller RPC as the paid evaluator. It has
// no model client, action executor, or retrieval override.
import fs from 'node:fs';
import path from 'node:path';
import {execFile} from 'node:child_process';
import {createHash,randomUUID} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {sourceLock} from './source-lock.mjs';
import {assessBehaviorCoverage,isMainVersion} from './behavior-coverage.mjs';

const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
export const coverageDigest=value=>hash(JSON.stringify(stable(value)));
const check=(ok,message)=>{if(!ok)throw Error(message);};
const read=file=>JSON.parse(fs.readFileSync(file,'utf8'));
const write=(file,value)=>{fs.writeFileSync(file,JSON.stringify(value,null,2)+'\n');return {path:path.basename(file),sha256:hash(fs.readFileSync(file))};};
export const evaluationVersion=v=>({id:v.id,policy_id:v.policy_id,experiences:v.experiences,
  ...(v.execution_policy===undefined?{}:{execution_policy:v.execution_policy}),
  ...(v.workflow===undefined?{}:{workflow:v.workflow})});

// Ignore only bookkeeping identifiers. Preserve ordering, role-specific advice,
// handoff claims/status/evidence and the association with the delivered lesson.
export function collaborationSemantics(context) {
  const input=context?.payload?.collaboration;
  if(input==null)return {experiences:[],incoming_handoffs:[]};
  check(Array.isArray(input.experiences)&&Array.isArray(input.incoming_handoffs),'invalid collaboration payload');
  const experiences=input.experiences.map(({id,...content})=>content);
  const byId=new Map(input.experiences.map((e,index)=>[e.id,experiences[index]]));
  const incoming_handoffs=input.incoming_handoffs.map(row=>{
    const {handoff_id,exposure_id,version_id,experience_id,...content}=row;
    check(byId.has(experience_id),'handoff is not linked to a delivered experience');
    return {...content,experience:byId.get(experience_id)};
  });
  return {experiences,incoming_handoffs};
}

// Advice wording and changed policy IDs alone cannot establish executable coverage.
export function executionSemantics(context) {
  const p=context?.payload??{};
  const handoffs=(p.collaboration?.incoming_handoffs??[]).map(row=>{
    const {handoff_id,exposure_id,version_id,experience_id,...claim}=row;return claim;
  });
  return {memory:p.memory??[],structured_context:p.structured_context??null,
    evidence:p.evidence??{},incoming_handoffs:handoffs};
}

export function coverageBinding({baseline,candidate,runtime_sha256,suite_sha256,input_manifest}) {
  return {runtime_sha256,suite_sha256,input_manifest_sha256:coverageDigest(input_manifest),
    baseline_sha256:coverageDigest(evaluationVersion(baseline)),candidate_sha256:coverageDigest(evaluationVersion(candidate)),
    baseline_id:baseline.id,candidate_id:candidate.id};
}

function frozenInput(row,base) {
  const main=row.intervention_scope==='main_workflow';
  check(['normal','failure'].includes(row.kind)&&(main?row.role==='main_workflow':['planner','monitor'].includes(row.role))&&row.stage==null,'unsupported frozen local role');
  check(typeof row.fixture_dir==='string'&&row.fixture_dir.length>0,'missing frozen fixture directory');
  const dir=fs.realpathSync(path.resolve(base,row.fixture_dir)),freezePath=path.join(dir,'freeze.json');
  const manifest=read(freezePath),files=manifest.files;
  check(files&&typeof files==='object'&&!Array.isArray(files)&&['controller.json','config.json'].every(k=>Object.hasOwn(files,k)),'frozen controller/config manifest required');
  const originalNames=['original-request.json','payload.json'].filter(k=>Object.hasOwn(files,k));
  check(main?['main-entry.json','main-prefix.json'].every(k=>Object.hasOwn(files,k)):originalNames.length>0,'archived original request missing from frozen manifest');
  for(const [name,sha] of Object.entries(files)) {
    check(/^[a-f0-9]{64}$/.test(sha),'invalid frozen input hash');
    const filename=fs.realpathSync(path.resolve(dir,name)),relative=path.relative(dir,filename);
    check(relative!==''&&relative!=='..'&&!relative.startsWith('..'+path.sep)&&!path.isAbsolute(relative),'frozen input outside fixture');
    check(hash(fs.readFileSync(filename))===sha,'frozen input hash mismatch: '+name);
  }
  const state=read(path.join(dir,'controller.json')),cfg=read(path.join(dir,'config.json'));
  check(state.taskId===row.task_id,'case task identity differs from frozen controller');
  check(!state.halted&&state.current&&Array.isArray(state.frames)&&state.frames.length>0,'live frozen role boundary required');
  check(cfg.structured_context===true&&cfg.adaptive_recovery===true,'unsupported frozen controller configuration');
  for(const frame of [...state.frames,...(state.transientFrames??[])])check(Object.hasOwn(files,`frames/${frame.id}.png`),'screenshot missing from frozen manifest');
  check(state.frames.some(f=>f.id===state.current),'current frozen frame missing');
  const originals=originalNames.map(name=>read(path.join(dir,name)));
  check(main||originals.every(value=>Array.isArray(value.messages)&&coverageDigest(value)===coverageDigest(originals[0])),'invalid or conflicting archived original requests');
  return {dir,freeze_sha256:hash(fs.readFileSync(freezePath)),files,source_identity:state.taskId+'/'+state.current};
}

function nativeContext({python,request,timeout_ms,coverage_dir}) {
  const requestFile=path.join(request.output_dir,'preflight-request.json');write(requestFile,request);
  return new Promise((resolve,reject)=>{
    execFile(python,[path.join(ROOT,'yz_source/python/coverage_preflight.py'),'--request',requestFile],
      {shell:false,windowsHide:true,timeout:timeout_ms,maxBuffer:64*1024*1024},(error,stdout,stderr)=>{
        try {
          const reply=stdout.trim()?JSON.parse(stdout.trim()):null;
          check(!error&&reply?.ok===true,'native input preflight refused: '+(reply?.error??(error?.killed?'timeout':error?.message)??'invalid reply'));
          const main=request.case.intervention_scope==='main_workflow';
          const artifactNames=main?['preflight-request.json','preflight-result.json','main-preflight.json','input.json']:['preflight-request.json','preflight-result.json','initial-payload.json','request-equivalence.json','input.json',
            ...(['execution_policy','workflow'].includes(request.case.intervention_scope)?['native-reference-context.json','native-reference-request.json','policy-source-records.json']:[]),
            ...(request.case.intervention_scope==='workflow'?['workflow-preflight.json']:[])];
          const artifacts=Object.fromEntries(artifactNames.map(name=>{
            const file=path.join(request.output_dir,name);return [name,{path:path.relative(coverage_dir,file).replaceAll('\\','/'),sha256:hash(fs.readFileSync(file))}];
          }));
          check(reply.result.model_calls===0&&reply.result.gui_actions===0&&
            (reply.result.original_request_equivalent===true||main&&request.arm==='candidate'&&reply.result.frozen_entry_verified===true),'invalid no-model preflight result');
          resolve({context:read(path.join(request.output_dir,'context.json')),task_id:reply.result.task_id,artifacts,
            workflow:main?read(path.join(request.output_dir,'main-preflight.json')):request.case.intervention_scope==='workflow'?read(path.join(request.output_dir,'workflow-preflight.json')):null});
        }catch(failure){reject(failure);}
      });
  });
}

export async function probeCoverage({baseline,candidate,runtime_sha256,suite_sha256,input_manifest,local_cases,base_dir,node,python,output_dir,timeout_ms=30000}) {
  fs.mkdirSync(output_dir,{recursive:true});
  const binding=coverageBinding({baseline,candidate,runtime_sha256,suite_sha256,input_manifest});
  const result={schema_version:1,producer:'native_frozen_controller_coverage',...binding,paid_calls:0,
    covered:false,reason_code:null,cases:[],interpretation:'Coverage establishes exposure only; candidate quality is unmeasured.'};
  for(const [index,row] of local_cases.entries()) {
    const item={case_id:row.case_id,task_id:row.task_id,kind:row.kind,role:row.role,covered:false};result.cases.push(item);
    try {
      const scope=row.intervention_scope??'collaboration';
      check(['collaboration','execution_policy','workflow','main_workflow'].includes(scope),'unknown intervention scope');
      const main=isMainVersion(baseline)||isMainVersion(candidate);
      check(!(baseline.workflow||candidate.workflow)||scope===(main?'main_workflow':'workflow'),'workflow evaluation requires explicit intervention_scope');
      check(!(baseline.execution_policy||candidate.execution_policy)||['execution_policy','workflow','main_workflow'].includes(scope),
        'execution-policy evaluation requires explicit intervention_scope');
      check(sourceLock(ROOT).sha256===runtime_sha256,'runtime source changed');
      const input=frozenInput(row,base_dir);item.freeze_sha256=input.freeze_sha256;
      if(main) {
        item.frozen_input_sha256=coverageDigest(Object.fromEntries(Object.entries(input.files).filter(([name])=>
          ['controller.json','config.json','main-entry.json'].includes(name)||name.startsWith('frames/'))));
        item.source_identity=input.source_identity;
      }
      const arms=[];
      for(const [arm,armVersion] of [['baseline',baseline],['candidate',candidate]]) {
        const armDir=path.join(output_dir,`${index}-${arm}-${randomUUID()}`);fs.mkdirSync(armDir);
        const request={schema_version:1,case:row,task_level:false,arm,version:evaluationVersion(armVersion),runtime_sha256,
          output_dir:armDir,budget_cny:1,allow_live:true,node,base_dir};
        // allow_live invokes strict archived-input validation. The separate
        // helper ends before meter creation and cannot invoke a model or GUI.
        const value=await nativeContext({python,request,timeout_ms,coverage_dir:output_dir});
        check(value.task_id===row.task_id,'native context task mismatch');
        const collaboration=collaborationSemantics(value.context);
        const semantics=scope==='main_workflow'?value.workflow.operations:scope==='workflow'?{context:executionSemantics(value.context),collaboration,workflow:value.workflow}:
          scope==='execution_policy'?executionSemantics(value.context):collaboration;
        item[arm]={context:write(path.join(output_dir,`${index}-${arm}-context.json`),value.context),
          preflight: value.artifacts,semantic_sha256:coverageDigest(semantics),experience_count:collaboration.experiences.length,handoff_count:collaboration.incoming_handoffs.length,
          ...(scope==='execution_policy'?{intervention_scope:scope}:{} )};
        if(main)item[arm+'_operations']=value.workflow.operations;
        arms.push(semantics);
      }
      check(coverageDigest(frozenInput(row,base_dir))===coverageDigest(input),'frozen fixture changed during probe');
      check(sourceLock(ROOT).sha256===runtime_sha256,'runtime source changed');
      item.covered=coverageDigest(arms[0])!==coverageDigest(arms[1]);item.status=item.covered?'covered':'no_semantic_difference';
    }catch(error){item.status='unverifiable_input';item.reason=error.message;}
  }
  const invalid=result.cases.some(row=>row.status==='unverifiable_input');
  result.covered=!invalid&&result.cases.some(row=>row.covered);
  result.reason_code=invalid?'unverifiable_local_input':result.covered?'covered':'suite_does_not_expose_candidate_change';
  result.behavior_coverage=assessBehaviorCoverage({baseline,candidate,cases:result.cases,runtime_sha256});
  if(!result.behavior_coverage.eligible){result.covered=false;result.reason_code='behavior_coverage_rejected';}
  write(path.join(output_dir,'coverage.json'),result);
  return result;
}
