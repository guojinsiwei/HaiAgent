import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {existsSync,mkdtempDisposableSync,writeFileSync} from 'node:fs';
import {homedir,tmpdir} from 'node:os';
import {registerHooks} from 'node:module';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {start} from '../evolution/cycle.mjs';
import {validateStudy} from '../scripts/validate-study.mjs';
import {reviewPolicyId} from '../src/review-timing.mjs';
import {seedPolicy} from '../src/evolved-policy.mjs';

const embedded=path.join(homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe');
const python=process.env.PYTHON || (existsSync(embedded)?embedded:'python3');
const stage=fileURLToPath(new URL('../scripts/stage-v8.py',import.meta.url));
const fixture=root=>start(root,{batches:[['alpha','beta']],holdout:['other']});

test('registration-only staging checks the exact round, solver, executable policies and split',()=>{
  using tmp=mkdtempDisposableSync(path.join(tmpdir(),'v8-plan-'));
  const {study,dir}=fixture(tmp.path);
  const output=execFileSync(python,['-B',stage,dir,'--node',process.execPath,'--plan-only'],{encoding:'utf8'});
  assert.deepEqual(JSON.parse(output),{mode:'develop-no-monitor',validation:study.studyId,tasks:study.tasks,
    sourceHash:study.sourceHash,policies:study.policies});
  const write=(file,value)=>writeFileSync(path.join(dir,file+'.json'),JSON.stringify(value));
  const {studyId,...body}=study;
  write('paired-study',{...body,studyId:'a'.repeat(64)});
  assert.throws(()=>validateStudy(dir),/Changed study/);
  for (const changes of [{parentId:body.candidateId},{candidateId:body.parentId},{policyFamily:'history-v5'},
       {monitorEnabled:true},{sourceHash:'0'.repeat(64)},{tasks:['other']},{tasks:['a','a']},
       {tasks:['../task']},{createdAt:'bad'},{policies:{...body.policies,other:seedPolicy()}}]) {
    const data={...body,...changes};
    write('paired-study',{...data,studyId:createHash('sha256').update(JSON.stringify(data)).digest('hex')});
    assert.throws(()=>validateStudy(dir));
  }
  write('paired-study',study);
  write('challenger',body.policies.incumbent);
  assert.throws(()=>validateStudy(dir),/policies differ/);
  write('challenger',{version:5,historyRepeats:3,stallThreshold:3});
  assert.throws(()=>validateStudy(dir));
});

test('shared host integration binds the registered pair, fails closed on alternate ingress and keeps the Monitor guard',()=>{
  using tmp=mkdtempDisposableSync(path.join(tmpdir(),'v8-host-'));
  const {study,dir}=fixture(tmp.path);
  const script=String.raw`
import importlib.util, json, sys
from pathlib import Path
spec=importlib.util.spec_from_file_location('v8',sys.argv[1])
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
host=m.host_module()
root=Path(sys.argv[2])
proto=dict(approved_ingress=dict(hostname='api-cn.relaycore.cn',pinned_ipv4=m.PEER),
           cross_task_memory=False,experiment=dict(concurrency=8),shared_provider_guard_sha256='a'*64)
host.write(root/'protocol.json',proto)
try: m.check_template(dict(proto,approved_ingress=dict(proto['approved_ingress'],pinned_ipv4='192.0.2.7')))
except ValueError: pass
else: raise AssertionError('Alternate ingress')
def stub(root, arms):
    assert arms==['incumbent','challenger']
    overlay=root/'budget-overlay/hld-new'
    overlay.mkdir(parents=True)
    (overlay/'container-run.mjs').write_text("delete env.DELTA_REVIEW_POLICY;\n['gpt-delta.patch.yml']")
    (overlay/'gpt-delta.patch.yml').write_text('/opt/hld-old/src/plugin.mjs\nmonitorEnabled: true')
    (overlay/'relay-gpt-responses.mjs').write_text('const context=gptRequestScope.getStore()??{};')
    (root/'timing_binding.py').write_text('policy=policy,file=')
    (root/'entry_probe.py').write_text("    pin=payload['workflowPin']")
    (root/'model_proxy.py').write_text('try:addresses=socket.getaddrinfo(host,port,family,socket.SOCK_STREAM)\nexcept OSError: raise')
def offline(template,project,inputs,mode,dest,check_only,task_cache):
    from monitor_ablation import install
    assert check_only and mode=='develop-no-monitor'
    assert (project/'scripts/timing_ingress.py').read_bytes()==(m.COMMON/'timing_ingress.py').read_bytes()
    arms=host.plan(inputs,mode,host.source_hashes(host.source_modules(project))[1])['policies']
    host.patch_host(dest,list(arms))
    install(dest,project,fixed_monitor_off=True)
    proxy=(dest/'model_proxy.py').read_text()
    compile(proxy,'model_proxy.py','exec')
    assert 'AI_NUMERICHOST' in proxy and m.PEER in proxy and 'getaddrinfo(host,' not in proxy
    overlay=dest/'budget-overlay/hld-new'
    assert 'monitorEnabled: false' in (overlay/'gpt-delta-monitor-off.patch.yml').read_text()
    assert 'monitor_ablation_contract_violation' in (overlay/'relay-gpt-responses.mjs').read_text()
    assert "monitorArm='monitor-off'" in (dest/'timing_binding.py').read_text()
    return (overlay/'container-run.mjs').read_text()
host.patch_host=stub
host.stage=offline
m.host_module=lambda:host
print(m.stage(root,root/'fixture',template=root,node=sys.argv[3],check_only=True))
`;
  const runner=execFileSync(python,['-B','-c',script,stage,dir,process.execPath],{encoding:'utf8'});
  for (const id of [study.studyId,study.sourceHash,study.parentId,study.candidateId]) assert.ok(runner.includes(id));
  assert.match(runner,/HLD_PLANNER_PROTOCOL/);
  assert.match(runner,/DELTA_V8_POLICY_ID/);
});

test('container admission binds both v8 treatments and rejects stale policy, protocol or role changes',async t=>{
  const entry=new URL('../scripts/monitor-ablation.mjs',import.meta.url);
  const hook=registerHooks({resolve(name,context,next){
    if (context.parentURL===entry.href) {
      const source=name==='node:fs'?'export const readFileSync=()=>globalThis.v7Policy,writeFileSync=(f,s)=>globalThis.v7Receipt=JSON.parse(s);':
        name==='/opt/hld-old/src/plugin.mjs'?'export const apply=()=>true,name="test",inject=[];':null;
      if (source) return {url:'data:text/javascript,'+encodeURIComponent(source),shortCircuit:true};
      if (name.startsWith('/opt/hld-old/src/')) return {url:new URL('../src/'+path.basename(name),entry).href,shortCircuit:true};
    }
    return next(name,context);
  }});
  const original=process.env;
  process.env={...original,DELTA_MONITOR_ARM:'monitor-off',HLD_PLANNER_PROTOCOL:'3',
    DELTA2_TASK_ID:'alpha',DELTA2_VALIDATION_ID:'a'.repeat(64)};
  delete process.env.DELTA2_WORKFLOW;
  t.after(()=>{hook.deregister();process.env=original;delete globalThis.v7Policy;delete globalThis.v7Receipt;});
  const {apply}=await import(entry);
  const config={enabled:true,full:true,semanticPlannerEnabled:true,monitorEnabled:false,criticEnabled:true};
  const challenger={...seedPolicy(),rules:[{action:'review',when:[{feature:'history',op:'gte',value:1}]}]};
  for (const [arm,policy] of Object.entries({incumbent:seedPolicy(),challenger})) {
    Object.assign(process.env,{DELTA_TRIAL_ARM:arm,DELTA_REVIEW_POLICY:'/opt/kz/review-'+arm+'.json',
      DELTA_V8_POLICY_ID:reviewPolicyId(policy)});
    globalThis.v7Policy=JSON.stringify(policy);
    assert.equal(await apply({},config),true);
    assert.deepEqual(globalThis.v7Receipt.policy,policy);
    assert.equal(globalThis.v7Receipt.trialArm,arm);
    for (const change of [{monitorEnabled:true},{criticEnabled:false},{semanticPlannerEnabled:false},
                          {explorationEnabled:false},{deltaReviewPolicy:'/other.json'}])
      await assert.rejects(apply({},{...config,...change}),/configuration/);
  }
  globalThis.v7Policy=JSON.stringify(seedPolicy());
  await assert.rejects(apply({},config),/Wrong registered/);
  process.env.DELTA_TRIAL_ARM='incumbent';
  await assert.rejects(apply({},config),/configuration/);
  process.env.DELTA_TRIAL_ARM='challenger';
  process.env.HLD_PLANNER_PROTOCOL='2';
  await assert.rejects(apply({},config),/configuration/);
});
