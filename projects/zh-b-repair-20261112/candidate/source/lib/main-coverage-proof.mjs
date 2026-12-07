// Shared fail-closed verification for paid admission and publication. The
// external runner remains responsible for the origin of archived artifacts.
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {assessBehaviorCoverage,isMainVersion} from './behavior-coverage.mjs';

const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const stable=x=>Array.isArray(x)?x.map(stable):object(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const hash=x=>createHash('sha256').update(x).digest('hex');
const digest=x=>hash(JSON.stringify(stable(x)));
const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const text=x=>typeof x==='string'&&x.trim().length>0;
const check=(ok,message)=>{if(!ok)throw Error('main coverage: '+message);};
const version=v=>({id:v.id,policy_id:v.policy_id,experiences:v.experiences,
  ...(v.execution_policy===undefined?{}:{execution_policy:v.execution_policy}),
  ...(v.workflow===undefined?{}:{workflow:v.workflow})});

function artifact(root,descriptor) {
  check(object(descriptor)&&Object.keys(descriptor).sort().join(',')==='path,sha256'&&text(descriptor.path)&&sha(descriptor.sha256),'invalid artifact descriptor');
  const filename=fs.realpathSync(path.resolve(root,descriptor.path)),relative=path.relative(root,filename);
  check(relative!==''&&relative!=='..'&&!relative.startsWith('..'+path.sep)&&!path.isAbsolute(relative),'artifact outside coverage root');
  check(fs.statSync(filename).isFile(),'artifact must be a file');
  const bytes=fs.readFileSync(filename);check(hash(bytes)===descriptor.sha256,'artifact hash mismatch');
  return JSON.parse(bytes.toString('utf8'));
}

export function validateMainCoverage({coverage,coverageRoot,baseline,candidate,runtime_sha256}) {
  const root=fs.realpathSync(path.resolve(coverageRoot));
  check(isMainVersion(baseline)&&isMainVersion(candidate),'both main workflow versions required');
  check(candidate.parent===undefined||candidate.parent===baseline.id,'candidate parent differs from baseline');
  check(object(coverage)&&coverage.schema_version===1&&coverage.producer==='native_frozen_controller_coverage'&&
    coverage.paid_calls===0&&coverage.covered===true&&coverage.reason_code==='covered'&&
    coverage.runtime_sha256===runtime_sha256&&coverage.baseline_id===baseline.id&&coverage.candidate_id===candidate.id&&
    coverage.baseline_sha256===digest(version(baseline))&&coverage.candidate_sha256===digest(version(candidate)),
    'matching native behavior coverage required');
  check(Array.isArray(coverage.cases)&&coverage.cases.length>0,'native behavior cases required');
  const ids=new Set();let changed=false;
  for(const row of coverage.cases) {
    check(object(row)&&text(row.case_id)&&!ids.has(row.case_id)&&text(row.task_id)&&row.role==='main_workflow'&&
      ['normal','failure'].includes(row.kind),'invalid or repeated behavior case');ids.add(row.case_id);
    for(const [side,v] of [['baseline',baseline],['candidate',candidate]]) {
      const saved=row[side]?.preflight;
      check(object(saved)&&['preflight-request.json','preflight-result.json','main-preflight.json','input.json'].every(k=>Object.hasOwn(saved,k)),
        'missing native behavioral probe artifacts');
      const records=Object.fromEntries(Object.entries(saved).map(([name,descriptor])=>[name,artifact(root,descriptor)]));
      artifact(root,row[side].context);
      const request=records['preflight-request.json'],prefix=records['main-preflight.json'],input=records['input.json'];
      const result=prefix?.result;
      check(object(request)&&request.schema_version===1&&request.arm===side&&request.task_level===false&&request.allow_live===true&&
        request.runtime_sha256===runtime_sha256&&digest(request.version)===digest(version(v)),
        'probe request version, arm or runtime differs from pinned evaluation');
      check(request.case?.case_id===row.case_id&&request.case.task_id===row.task_id&&request.case.kind===row.kind&&
        request.case.role==='main_workflow'&&request.case.stage==null&&request.case.intervention_scope==='main_workflow',
        'probe request case differs from coverage case');
      check(object(result)&&result.schema_version===1&&result.producer==='native_main_input_preflight'&&
        result.task_id===row.task_id&&text(result.frame_id)&&result.runtime_sha256===runtime_sha256&&result.policy_id===v.policy_id&&
        result.model_calls===0&&result.gui_actions===0&&result.frozen_entry_verified===true&&
        typeof result.original_request_equivalent==='boolean'&&typeof result.stopped_on_input_change==='boolean'&&
        result.original_request_equivalent===!result.stopped_on_input_change&&
        (side==='candidate'||result.original_request_equivalent===true)&&Number.isSafeInteger(result.replayed_calls)&&
        result.replayed_calls>=0&&result.replayed_calls<=64&&digest(records['preflight-result.json'])===digest(result),
        'probe result task, policy, runtime or request-equivalence evidence differs');
      check(row.source_identity===result.task_id+'/'+result.frame_id,'behavior source identity differs from native probe');
      check(Array.isArray(prefix.operations)&&digest(prefix.operations)===digest(row[side+'_operations'])&&
        row[side].semantic_sha256===digest(prefix.operations),'behavior operations differ from native frozen probe');
      check(input?.schema_version===1&&input.task_id===row.task_id&&input.role==='main_workflow'&&
        input.intervention_scope==='main_workflow'&&input.boundary==='before_main_entry'&&
        digest(input.expect)===digest(request.case.expect)&&object(input.freeze_files)&&
        ['controller.json','config.json','main-entry.json','main-prefix.json',`frames/${result.frame_id}.png`].every(k=>Object.hasOwn(input.freeze_files,k))&&
        Object.values(input.freeze_files).every(sha),'frozen probe input identity or manifest differs');
      check(row.frozen_input_sha256===digest(Object.fromEntries(Object.entries(input.freeze_files).filter(([name])=>
        ['controller.json','config.json','main-entry.json'].includes(name)||name.startsWith('frames/')))),
        'behavior distinct input fingerprint differs from frozen files');
    }
    check(row.baseline.preflight['input.json'].sha256===row.candidate.preflight['input.json'].sha256,'behavior paired frozen inputs differ');
    const differs=digest(row.baseline_operations)!==digest(row.candidate_operations);
    check(row.covered===differs&&row.status===(differs?'covered':'no_semantic_difference'),'behavior coverage classification differs from native operations');
    changed||=differs;
  }
  check(changed,'coverage has no observed semantic change');
  const behavior=assessBehaviorCoverage({baseline,candidate,cases:coverage.cases,runtime_sha256});
  check(behavior.eligible&&digest(behavior)===digest(coverage.behavior_coverage),'behavior coverage rejected or report changed');
  return coverage;
}
