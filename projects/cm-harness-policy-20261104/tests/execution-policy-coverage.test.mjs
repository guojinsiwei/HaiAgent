// Synthetic frozen inputs, actual controller and no model/API/GUI calls.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {SUZController} from '../yz_source/src/controller.mjs';
import {experienceId,configId} from '../yz_source/src/collaboration-experience.mjs';
import {probeCoverage,coverageBinding,executionSemantics} from '../lib/coverage.mjs';
import {sourceLock} from '../lib/source-lock.mjs';
const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const IMAGE='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const sha=b=>createHash('sha256').update(b).digest('hex');
const content={condition:'A dialog prerequisite is unclear',avoid_when:'The prerequisite is observed',lesson:'Inspect the prerequisite',
  roles:{planner:'Identify the prerequisite',solver:'Inspect the prerequisite',monitor:'Check observed result'},signals:['dialog']};
const lesson={...content,id:experienceId(content)};
const idle={schema_version:1,rules:[]};
const omit={schema_version:1,rules:[{id:'omit_stale',target:'handoff',when:{all:[]},
  select:{field:'record.same_frame',op:'eq',value:false},effect:{omit:true}}]};
const ver=(experiences,policy,id)=>({id,policy_id:configId(experiences,policy),experiences,...(policy?{execution_policy:policy}:{})});
const write=(p,v)=>fs.writeFileSync(p,JSON.stringify(v));
function fixture(t,{oldPolicy=null,withLesson=true,role='monitor'}={}) {
  const base=path.join(ROOT,'.test-tmp');fs.mkdirSync(base,{recursive:true});
  const dir=fs.mkdtempSync(path.join(base,'execution-coverage-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const source=path.join(dir,'fixture');fs.mkdirSync(path.join(source,'frames'),{recursive:true});
  const experiences=withLesson?[lesson]:[];
  const evolution={schema_version:1,mode:'enforce',version_id:configId(experiences,oldPolicy),experiences,
    ...(oldPolicy?{execution_policy:oldPolicy}:{})};
  const c=new SUZController({taskId:'heldout-synthetic',instruction:'Inspect dialog',structuredContext:true,adaptiveRecovery:true,
    collaborationEvolution:evolution});c.observe({base64:IMAGE});
  if(role==='planner') {
    c.context('planner');c.apply('planner',{task_model:{problem:'Inspect dialog',environment:'editor',unknowns:[]},
      new_routes:[{id:'N1',hypothesis:'Inspect dialog',mechanism:'Inspect editor dialog',target:'dialog',steps:['inspect','verify'],
        progress_signal:'dialog visible',abandon_when:'blocked',evidence_ids:[]}],
      evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'inspect',evidence_ids:[]}],evidence_ids:[],reason:'dialog visible',collaboration_review:[]});
    for(let i=1;i<=3;i++) {
      c.propose({actions:['WAIT'],description:'Inspect dialog'});c.observe({base64:IMAGE});c.context('monitor');
      const id=c.state.recent.at(-1);c.apply('monitor',{verdict:'uncertain',reason:'Inspect prerequisite',evidence_ids:[id],
        latest_action:{evidence_id:id,outcome:'uncertain',reason:'Not verified',next_step:'Inspect dialog'},
        memories:[{kind:'finding',conclusion:'Dialog observation '+i,condition:i===1?'save prerequisite visible':'dialog visible',
          operation:'Inspect',next_step:'Inspect',evidence_ids:[id]}],collaboration_review:[]});
    }
    // Synthetic post-Converter-failure entry: no refresh call may cross this fixture.
    c.state.lastConverterAttemptFrame=c.state.current;c.state.activeRoleErrors.converter={step:c.state.step,reason:'synthetic failed conversion'};
  }
  if(withLesson)c.state.collaboration={next_exposure:1,next_handoff:2,actions:[],exposures:{},handoffs:[{
    experience_id:lesson.id,handoff_id:'CH1',role:'planner',decision:'apply',reason:'Older dialog was inspected',
    handoff:'Earlier inspection claimed the prerequisite held',evidence_ids:[],frame_id:'F999',route_id:null,step:0}]};
  const context=c.context(role);
  const cfg={structured_context:true,adaptive_recovery:true,active_verification:false,route_feedback:false,
    role_model:'synthetic-role',solver_model:'synthetic-solver',max_output_tokens:2048};
  const payload={model:'synthetic-role',temperature:0,max_tokens:2048,messages:[{role:'system',content:context.system},
    {role:'user',content:[{type:'text',text:JSON.stringify(context.payload)},...context.images.flatMap(f=>[
      {type:'text',text:'Screenshot '+f.id},{type:'image_url',image_url:{url:f.dataUrl}}])]}]};
  write(path.join(source,'controller.json'),c.snapshot());write(path.join(source,'config.json'),cfg);
  write(path.join(source,'original-request.json'),payload);
  for(const f of c.state.frames)fs.writeFileSync(path.join(source,'frames',f.id+'.png'),Buffer.from(IMAGE,'base64'));
  const names=['controller.json','config.json','original-request.json',...c.state.frames.map(f=>'frames/'+f.id+'.png')];
  write(path.join(source,'freeze.json'),{files:Object.fromEntries(names.map(n=>[n,sha(fs.readFileSync(path.join(source,n)))]))});
  const row={case_id:'policy-local',task_id:c.taskId,kind:'failure',role,fixture_dir:source,intervention_scope:'execution_policy',
    expect:{checks:[{path:'answer.verdict',equals:'uncertain'}]}};
  const options=(baseline,candidate)=>({baseline,candidate,runtime_sha256:sourceLock(ROOT).sha256,suite_sha256:'a'.repeat(64),
    input_manifest:[],local_cases:[row],base_dir:dir,node:process.execPath,python:'python',output_dir:path.join(dir,'probe')});
  return {row,options,dir};
}
test('an execution policy is bound even when experience text is unchanged',()=>{
  const common={baseline:ver([lesson],null,'a'),runtime_sha256:'r',suite_sha256:'s',input_manifest:[]};
  assert.notDeepEqual(coverageBinding({...common,candidate:ver([lesson],idle,'b')}),
    coverageBinding({...common,candidate:ver([lesson],omit,'b')}));
  assert.deepEqual(executionSemantics({payload:{collaboration:{experiences:[lesson],incoming_handoffs:[]}}}),
    executionSemantics({payload:{collaboration:{experiences:[{...lesson,lesson:'Changed advice'}],incoming_handoffs:[]}}}));
});
test('explicit scope is required before any native or paid policy evaluation',async t=>{
  const f=fixture(t);delete f.row.intervention_scope;
  const report=await probeCoverage(f.options(ver([lesson],null,'a'),ver([lesson],omit,'b')));
  assert.equal(report.covered,false);assert.equal(report.paid_calls,0);
  assert.match(report.cases[0].reason,/explicit intervention_scope/);
});
test('native handoff omission is detected and archived-policy reference supports later generations',async t=>{
  const f=fixture(t,{oldPolicy:idle});
  const options=f.options(ver([lesson],idle,'a'),ver([lesson],omit,'b'));
  const report=await probeCoverage(options);
  assert.equal(report.covered,true,JSON.stringify(report));assert.equal(report.paid_calls,0);
  assert.equal(report.cases[0].baseline.handoff_count,1);assert.equal(report.cases[0].candidate.handoff_count,0);
  const relative=report.cases[0].candidate.preflight['request-equivalence.json'].path;
  const check=JSON.parse(fs.readFileSync(path.join(options.output_dir,relative)));
  assert.equal(check.whole_record_sources_verified,true);assert.equal(check.intervention_scope,'execution_policy');
});
test('removing an already active policy reconstructs its historical request faithfully',async t=>{
  const f=fixture(t,{oldPolicy:omit});
  const report=await probeCoverage(f.options(ver([lesson],omit,'a'),ver([lesson],null,'b')));
  assert.equal(report.covered,true,JSON.stringify(report));assert.equal(report.cases[0].baseline.handoff_count,0);
  assert.equal(report.cases[0].candidate.handoff_count,1);
});
test('advice-only changes cannot masquerade as executable-policy coverage',async t=>{
  const f=fixture(t,{withLesson:false});
  const report=await probeCoverage(f.options(ver([],idle,'a'),ver([lesson],idle,'b')));
  assert.equal(report.covered,false);assert.equal(report.reason_code,'suite_does_not_expose_candidate_change');
});
test('Planner memory policy is verified against the original recall universe and full source records',async t=>{
  const f=fixture(t,{withLesson:false,role:'planner',oldPolicy:idle});
  const rank={schema_version:1,rules:[{id:'prioritize_prerequisite',target:'memory',when:{all:[]},
    select:{field:'record.text',op:'contains',value:'save prerequisite'},effect:{priority:7}}]};
  const report=await probeCoverage(f.options(ver([],idle,'a'),ver([],rank,'b')));
  assert.equal(report.covered,true,JSON.stringify(report));assert.equal(report.paid_calls,0);
  assert.equal(report.cases[0].candidate.experience_count,0);
});
