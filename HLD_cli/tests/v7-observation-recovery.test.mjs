import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Policy,configuration} from '../src/policy.mjs';
import {ObservationGuard,observationIdentity} from '../src/observation-guard.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {unobservedCommandState} from '../src/workspace.mjs';

const corpus=new URL('../verification/recent-trajectory-audit-20261202/corpus/',import.meta.url);
const manifest=JSON.parse(readFileSync(new URL('manifest.json',corpus)));
function outcomes(task,campaign,arm='hld-new') {
  const t=manifest.trials.find(t=>t.kind==='jobs'&&t.task===task&&t.campaign.includes(campaign)&&t.row?.arm===arm);
  assert.ok(t,'real trajectory fixture exists');
  return t.event_files.flatMap(f=>readFileSync(new URL(f,corpus),'utf8').trim().split('\n').map(JSON.parse))
    .filter(e=>e.event==='outcome'&&e.evidence).map(e=>e.evidence);
}
const call=(command,id='c')=>({name:'bash',callId:id,arguments:{command}});
const receipt={executed:true,complete:true,exitCode:0,clean:true,stdout:'value=6\n',stderr:''};

test('real WAL repeats are refused across route and checkpoint changes; no task stop',()=>{
  const rows=outcomes('db-wal-recovery','paired5'),p=new Policy({semanticPlannerEnabled:true});let blocked=0;
  for(const r of rows){
    const c={name:'bash',callId:r.callId,arguments:r.arguments??{command:r.command}};
    const decision=p.before(c,r.before);
    if(decision.reason==='repeated_observation_without_progress'){blocked++;assert.equal(decision.executed,false);continue;}
    p.state.next=Number(r.id.slice(1));p.observe(c,r,r.before,r.after);
  }
  assert.ok(blocked>=310,`suppressed ${blocked} observed duplicates`);
  const last=rows.at(-1),q=new Policy(p.config,p.state);q.state.advisory=true;
  assert.equal(q.before(call(last.command,'restart'),last.after).allowed,false);
  assert.equal(q.before(call(last.command,'changed'),'sha256:changed-input').allowed,true);
  assert.equal(q.before(call('python3 recover.py','new-route'),last.after).allowed,true);
});

test('real FEAL renamed scripts with unchanged body and timing-only output cannot evade guard',()=>{
  const rows=outcomes('feal-differential-cryptanalysis','recovery5','hld-old').filter(r=>Number(r.id.slice(1))>=97);
  assert.equal(rows.length,49);
  const p=new Policy({semanticPlannerEnabled:true});let blocked=0;
  for(const r of rows){const c={name:'bash',callId:r.callId,arguments:r.arguments};
    if(!p.before(c,r.before).allowed){blocked++;continue;}
    p.state.next=Number(r.id.slice(1));p.observe(c,r,r.before,r.after);
  }
  assert.equal(blocked,46);
});

test('real FEAL larger slice bounds on the same five pairs add no observations',()=>{
  const rows=outcomes('feal-differential-cryptanalysis','random5','hld-old').filter(r=>{
    const n=Number(r.id.slice(1));return n>=13&&n<=28||n>=31&&n<=98;
  });
  assert.equal(rows.length,84);
  assert.equal(new Set(rows.map(r=>observationIdentity({name:'bash',arguments:r.arguments}))).size,1);
  const g=new ObservationGuard();let blocked=0;
  for(const r of rows){const c={name:'bash',arguments:r.arguments};
    if(g.before(c,r.before)){blocked++;continue;}
    g.observe(c,r,r.before,r.after,r.id);
  }
  assert.equal(blocked,81);
  const cmd=rows[0].command;
  assert.notEqual(observationIdentity(call(cmd)),observationIdentity(call(cmd.replace('range(5)','range(6)'))));
  assert.notEqual(observationIdentity(call(cmd)),observationIdentity(call(cmd.replace('pairs[:5]','pairs[:4]'))));
});

test('changed inputs, changed script body, explicit metric and justified retry remain available',()=>{
  const g=new ObservationGuard(),c=call('python3 -c "print(6)"');
  for(let i=0;i<3;i++)g.observe(c,receipt,'sha256:a','sha256:a',`E${i}`);
  assert.ok(g.before(c,'sha256:a'));
  assert.equal(g.before(c,'sha256:b'),null);
  assert.equal(g.before(call('python3 -c "print(7)"'),'sha256:a'),null);
  assert.equal(g.before(c,'sha256:a',{justifiedRetry:true}),null);
  assert.equal(g.before(c,'sha256:a',{metric:true}),null);
  const a="cat > probe1.py <<'PY'\nprint(__file__)\nPY\npython probe1.py";
  assert.notEqual(observationIdentity(call(a)),observationIdentity(call(a.replaceAll('probe1','probe2'))));
});

test('unfinished background jobs and unknown incomplete returns never establish repeated success',()=>{
  for(const extra of [{complete:false},{jobStage:'poll'},{jobStage:'launch'},{nativeToolError:true},{timedOut:true}]){
    const g=new ObservationGuard(),c=call('python3 job.py');
    for(let i=0;i<8;i++)g.observe(c,{...receipt,...extra},'sha256:a','sha256:a',`E${i}`);
    assert.equal(g.before(c,'sha256:a'),null);
  }
  const g=new ObservationGuard(),c=call('python3 job.py');c.arguments.run_in_background=true;
  for(let i=0;i<8;i++)g.observe(c,receipt,'sha256:a','sha256:a',`E${i}`);
  assert.equal(g.before(c,'sha256:a'),null);
});

test('live network queries get bounded backoff guidance without cached execution claims',()=>{
  const g=new ObservationGuard(),c=call('python3 -c "import urllib.request; print(urllib.request.urlopen(url).read())"');
  assert.equal(unobservedCommandState(c.arguments.command),true);
  for(let i=0;i<3;i++)g.observe(c,{...receipt,stdout:'dynamic page '+i},'unknown:dynamic_command_state','unknown:dynamic_command_state',`E${i}`);
  assert.equal(g.before(c,'unknown:dynamic_command_state'),null,'changed live evidence is not a repeat proof');
  g.stalled([{tool:'bash',arguments:c.arguments}]);
  const blocked=g.before(c,'unknown:dynamic_command_state');assert.equal(blocked.reason,'repeated_external_query_needs_new_evidence');
  assert.equal(blocked.evidence.external_state_verified,false);assert.equal(blocked.executed,false);
  g.state.rows[0].lastAt-=61000;assert.equal(g.before(c,'unknown:dynamic_command_state'),null);
  assert.equal(g.before(call(c.arguments.command.replace('url','other_url')),'unknown:dynamic_command_state'),null);
});

test('random sampling and explicit process polls are never treated as cached network queries',()=>{
  for(const c of [call('python3 -c "import random; print(random.random())"'),call('ps -p 123 -o etime,stat'),call('tail -20 train.log')]) {
    const g=new ObservationGuard();
    for(let i=0;i<8;i++)g.observe(c,receipt,'sha256:a','sha256:a',`E${i}`);
    assert.equal(g.before(c,'sha256:a'),null);
  }
});

test('git metadata or service intervention permits a fresh external query',()=>{
  const g=new ObservationGuard(),c=call('git status --porcelain');
  for(let i=0;i<3;i++)g.observe(c,receipt,'sha256:a','sha256:a',`E${i}`);
  assert.ok(g.before(c,'sha256:a'));
  g.observe(call('git commit --allow-empty -m checkpoint'),receipt,'sha256:a','sha256:a','E4');
  assert.equal(g.before(c,'sha256:a'),null);
});

test('admitted native repair and background launch permit live refresh; reads and metadata do not',()=>{
  for(const action of [{name:'write',arguments:{file_path:'config'}},{name:'edit',arguments:{file_path:'config'}},
    {name:'bash',arguments:{command:'python service.py',run_in_background:true}},
    {name:'read',arguments:{file_path:'config'}},{name:'kz_strategy',arguments:{}}]){
    const p=new Policy(),c=call('curl https://example.invalid');
    for(let i=0;i<3;i++)p.observe(c,receipt,'unknown:dynamic_command_state','unknown:dynamic_command_state');
    assert.equal(p.before(c,'unknown:dynamic_command_state').allowed,false);
    p.noteAction({...action,callId:'intervention'});
    assert.equal(p.before(c,'unknown:dynamic_command_state').allowed,!['read','kz_strategy'].includes(action.name));
  }
});

const route=(id,mechanism)=>({id,hypothesis:'Premise '+id,mechanism,target:'output',steps:['inspect','implement'],progress_signal:'new artifact',abandon_when:'contradicted',evidence_ids:[],status:'ready',executions:0,reviewed_at:0,evidence_ids_observed:[]});
test('planner keeps pending repair instead of selecting stale history; recovery cooldown bounded',()=>{
  const p=new SemanticPlanner(configuration({semanticPlannerEnabled:true}));
  p.state.routes=[{...route('D1','old'),status:'active'},{...route('D2','stale'),evaluation:{suitability:1,assessment_source:'carried_history'}}];
  p.state.active='D1';p.state.pending={kind:'monitor_stalled',evidence_ids:[]};p.state.lastAttemptClock=10;
  for(let i=0;i<8;i++)p.unavailable('field missing',10);
  assert.equal(p.state.active,'D1');assert.equal(p.state.pending.kind,'monitor_stalled');
  assert.equal(p.due(14),true);assert.equal(p.state.switches,0);
});

test('planner reports missing route field and never mutates registry on malformed output',()=>{
  const p=new SemanticPlanner(configuration({semanticPlannerEnabled:true}));
  const r=route('D1','approach');delete r.abandon_when;
  const a={task_model:{problem:'p',environment:'e',unknowns:[]},routes:[r],reason:'r',evidence_ids:[],evaluations:[]};
  assert.throws(()=>p.accept(a,{},0),/routes\[0\]\.abandon_when/);assert.equal(p.state.routes.length,0);
});

test('exact retained route proposals can become current reevaluations without route proliferation',()=>{
  const p=new SemanticPlanner(configuration({semanticPlannerEnabled:true}));
  const old={...route('D1','current'),status:'active'},alt=route('D2','alternative');
  p.state.routes=[old,alt];p.state.active='D1';p.state.nextRouteId=3;p.state.pending={kind:'monitor_stalled',evidence_ids:[]};
  const evaluate=(id,score,source='current_model')=>({route_id:id,suitability:score,disposition:'retain',reason:'current evidence',evidence_ids:[],assessment_source:source});
  const a={routes:[{...alt,id:'D3'}],evaluations:[evaluate('D1',.2),evaluate('D2',.3,'carried_history'),evaluate('D3',.9)],selected_route_id:'D3',reason:'test alternative',evidence_ids:[],contrast:{dimension:'mechanism',previous:'current',next:'alternative',reason:'different method'}};
  p.accept(a,{},4);assert.equal(p.state.active,'D2');assert.equal(p.state.routes.length,2);assert.equal(p.state.nextRouteId,3);
  assert.equal(p.state.routes.find(r=>r.id==='D2').evaluation.suitability,.9);
  const bad=structuredClone(a);bad.routes[0].evidence_ids=['E999'];
  assert.throws(()=>p.accept(bad,{},8),/routes\[0\]\.evidence_ids/);
});
