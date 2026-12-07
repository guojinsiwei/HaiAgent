import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {advanceReceiptWindow,comparisonFamily} from '../src/route-receipts.mjs';

const archive=JSON.parse(gunzipSync(readFileSync(new URL('fixtures/archived-receipts.json.gz',import.meta.url))));
const archived=archive['current/path-tracing'];
const rowAt=id=>structuredClone(archived.rows.find(r=>r.id==='E'+id));
function setup() {
  const task=new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy=new Policy();
  const planner=task.planner;
  for(const id of ['D1','D2','D3'])planner.state.routes.push({id,steps:['measure','confirm'],status:'ready',
    executions:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
  planner.select('D1',0,{reason:'inspect'});
  return {task,planner,policy};
}
function send(planner,row,command,obligation=null) {
  row.arguments={command};const call={name:row.tool,callId:row.callId,arguments:row.arguments};
  planner.dispatch(call);planner.observe(row,obligation);return row;
}

test('a progress judgment supported only by a repeated fitting check stays uncertain; independent evidence and intentional resampling remain valid',()=>{
  const {task,planner}=setup(), evidence={};
  const rows=archive['current/raman-fitting'].rows.filter(row=>/^E3[1-6]$/.test(row.id));
  assert.equal(rows.length,6);
  assert.equal(new Set(rows.map(row=>row.key)).size,1);
  for(const original of rows) {
    // Use the same placeholder command for the recorded identical command key.
    const row=send(planner,structuredClone(original),'node fit.cjs');
    task.state.scope=row.after;evidence[row.id]=row;
  }
  const report={verdict:'progress',reason:'The fit completed again.',evidence_ids:['E35','E36'],memories:[]};
  assert.equal(task.acceptMonitor(report,evidence).verdict,'uncertain');
  assert.equal(task.state.monitor.reported_verdict,'progress');
  assert.equal(task.acceptMonitor({...report,verdict:'necessary_retry'},evidence).verdict,'necessary_retry');
  evidence.E37={...evidence.E36,id:'E37',checkStatus:'public_check_passed'};
  assert.equal(task.acceptMonitor({...report,evidence_ids:['E37']},evidence).verdict,'progress');
});
const scan=offset=>archived.example_commands.E100.replace('[72:76]','['+offset+':'+(offset+4)+']');

test('only an unambiguous confirmed missing output supplies a fallback route obligation',()=>{
  const {task}=setup();
  task.state.delivery={requested_artifacts:['one.out','two.out']};
  assert.equal(task.routeObligation({'one.out':'missing','two.out':'file:present'}),'missing:one.out');
  assert.equal(task.routeObligation({'one.out':'missing','two.out':'missing'}),null);
  assert.equal(task.routeObligation({'one.out':'file:present','two.out':'unknown'}),null);
});

test('real equal output windows span command spellings and route IDs; unrelated outcomes break the consecutive run',()=>{
  for(const [dataset,first,last] of [[archived,100,234],[archive['current/write-compressor'],206,291]]) {
    const seq=dataset.rows.filter(r=>Number(r.id.slice(1))>=first && Number(r.id.slice(1))<=last);
    let w=null;
    for(const row of seq)w=advanceReceiptWindow(w,row);
    assert.equal(w.count,last-first+1);assert.ok(new Set(seq.map(r=>r.key)).size>5);
    for(const replacement of [{before:'unknown:dynamic_command_state'},{jobStage:'final'},{complete:false},{nativeToolError:true},
      {tool:'read'},{stdout:'',stderr:''},{callId:'kz-critic-101'}])
      assert.equal(advanceReceiptWindow(w,{...seq.at(-1),...replacement}),null);
    assert.equal(advanceReceiptWindow(w,seq.at(-1),'G2@1').count,1);
  }
});

test('replay of the light trace links two routes and carries the actual Monitor check through to execution',()=>{
  const {task,planner,policy}=setup(), evidence={};
  for(let n=100;n<=105;n++){
    if(n===103)planner.select('D2',n,{reason:'different direction'});
    const row=send(planner,rowAt(n),scan(72+(n-100)*4));evidence[row.id]=row;
  }
  const review={verdict:'stalled',evidence_ids:['E102','E105'],reason:'Slices remain empty',next_check:'Measure the length before selecting another slice.'};
  planner.monitor(review,evidence);assert.equal(planner.state.pending.kind,'monitor_stalled');
  assert.equal(planner.view().pending.handoff.next_check,review.next_check);
  planner.select('D3',110,{reason:'try a new measurement'});
  const r=send(planner,rowAt(106),scan(96));assert.equal(planner.view().route_check.status,'repeated_receipt');
  const next={name:'bash',callId:'next',arguments:{command:scan(100)}};
  assert.equal(task.before(next,policy,r.after).reason,'route_check_repeated');
  assert.equal(task.before(next,policy,r.after).allowed,true);
  for(let n=107;n<=111;n++)send(planner,rowAt(n),scan((n-100)*4+72));
  assert.equal(task.before(next,policy,r.after).reason,'route_check_repeated');
  assert.equal(task.before({...next,arguments:{command:'python -c "print(len(data))"'}},policy,r.after).allowed,true);
  policy.propose({tool:'bash',arguments:next.arguments,evidence_ids:['E111'],strategy_adjustment:'One additional scan measures the adjacent range.'},{visibleEvidence:['E111']});
  assert.equal(task.before(next,policy,r.after).allowed,true);
  assert.equal(task.before(next,policy,'sha256:'+'f'.repeat(64)).allowed,true);
  send(planner,{...rowAt(112),rawHashes:{...r.rawHashes,stdout:'b'.repeat(64)}},'measure length');
  assert.equal(planner.view().route_check.status,'different_receipt');
  assert.ok(planner.drain().some(e=>e.event==='semantic_route_followup' && e.status==='different_receipt' && e.task_success===null));
});

test('only recent evidence from the same objective and tracked workspace supports a cross-route Monitor handoff',()=>{
  function attempt({oldGoal='G1@1',newGoal='G1@1',oldScope=rowAt(100).before,proof=false}={}) {
    const {planner}=setup();const a=send(planner,{...rowAt(100),before:oldScope},'read measurements',oldGoal);
    planner.select('D2',103,{reason:'alternative interpretation'});
    const b=send(planner,rowAt(101),'measure quality',newGoal);
    if(proof)b.goalProofs=[{goal_id:'G1',revision:1,evidence_id:b.id,targets:{model:'file:a'}}];
    planner.monitor({verdict:'stalled',reason:'same target',next_check:'exercise interface',evidence_ids:[a.id,b.id]},
      {[a.id]:a,[b.id]:b},newGoal,b.goalProofs);
    return planner.state.pending?.kind??null;
  }
  assert.equal(attempt(),'monitor_stalled');
  assert.equal(attempt({proof:true}),'monitor_stalled');
  for(const options of [{oldGoal:'G2@1'},{newGoal:'G1@2'},{oldScope:'unknown:dynamic_command_state'}])
    assert.equal(attempt(options),null);
});

test('planner backoff and incidental observations keep a stuck obligation available to the Solver',()=>{
  const {planner}=setup();
  planner.state.routes=planner.state.routes.filter(r=>r.id==='D1');
  const goal='G1@2';
  for(let n=100;n<=105;n++)send(planner,rowAt(n),scan(n),goal);
  planner.started(106);
  planner.unavailable('invalid planner reply',106);
  assert.equal(planner.active().id,'D1');
  assert.equal(planner.view().route_check.status,'awaiting_receipt');
  assert.equal(planner.due(106),false);
  for(let n=106;n<=111;n++)send(planner,rowAt(n),scan(n),goal);
  const c={name:'bash',callId:'another',arguments:{command:scan(113)}}, scope=rowAt(111).after;
  assert.equal(planner.before(c,scope,goal).reason,'route_check_repeated');
  send(planner,{...rowAt(112),rawHashes:{stdout:'b'.repeat(64),stderr:rowAt(112).rawHashes.stderr}},'ls',goal);
  assert.equal(planner.view().route_check.status,'different_receipt');
  assert.equal(planner.view().route_check.goal_progress,null);
  assert.equal(planner.before(c,scope,goal).reason,'route_check_repeated');
  send(planner,{...rowAt(113),after:'sha256:'+'3'.repeat(64)},'touch scratch',goal);
  assert.equal(planner.view().route_check.goal_progress,null);
  assert.equal(planner.before(c,'sha256:'+'3'.repeat(64),goal),null);
  const proof={goal_id:'G1',revision:2,evidence_id:'E114',targets:{'model':'file:d8'}};
  send(planner,{...rowAt(114),goalProofs:[proof]},'measure output',goal);
  assert.equal(planner.view().route_check.status,'new_local_proof');
  assert.equal(planner.before(c,scope,goal),null);
});

test('both archived numbered commands match their own family; changing the source, data or width keeps an independent check',()=>{
  const c=archive['current/write-compressor'].example_commands;
  const key=command=>comparisonFamily({command});
  assert.equal(key(c.E206),key(c.E207));
  assert.equal(key(archived.example_commands.E100),key(archived.example_commands.E101));
  assert.notEqual(key(c.E206),key(c.E207.replace('static int radix = 255','static int radix = 127')));
  assert.notEqual(key(c.E206),key(c.E207.replace('/tmp/tiny.txt','/tmp/tiny2.txt')));
  assert.notEqual(key(scan(100)),key(scan(100).replace('[100:104]','[100:105]')));
});

test('explicit sample justification covers six actual matching receipts; a reset window grants no additional samples',()=>{
  const {planner}=setup(), goal='G1@1', scope=rowAt(100).after;
  const call=n=>({name:'bash',callId:'E'+n,arguments:{command:scan(n)}});
  for(let n=100;n<=111;n++)send(planner,rowAt(n),scan(n),goal);
  const first=call(112);
  assert.equal(planner.before(first,scope,goal).reason,'route_check_repeated');
  assert.equal(planner.before(first,scope,goal,{tool:'bash',arguments:first.arguments,
    evidence_ids:['E111'],strategy_adjustment:'Sample six adjacent slice offsets.'}),null);
  assert.equal(planner.state.receiptGuard.retry.remaining,6);
  assert.equal(planner.before(call(113),scope,goal).reason,'route_check_repeated');
  send(planner,rowAt(112),scan(112),goal);
  assert.equal(planner.state.receiptGuard.retry.remaining,5);
  send(planner,{...rowAt(113),rawHashes:{...rowAt(113).rawHashes,stdout:'f'.repeat(64)}},'ls',goal);
  assert.equal(planner.state.receiptGuard.retry.remaining,5);
  // Parallel permissions reserve the five unobserved slots without spending
  // quota until the corresponding native outcomes actually arrive.
  for(let n=114;n<=118;n++)assert.equal(planner.before(call(n),scope,goal),null);
  assert.equal(planner.before(call(119),scope,goal).reason,'route_check_repeated');
  for(let n=114;n<=118;n++)send(planner,rowAt(n),scan(n),goal);
  assert.equal(planner.state.receiptGuard.retry,undefined);
  assert.equal(planner.before(call(119),scope,goal).reason,'route_check_repeated');
  assert.deepEqual(planner.drain().filter(e=>e.event==='semantic_repeat_retry_observed').map(e=>e.remaining),[5,4,3,2,1,0]);
});

test('a necessary-retry verdict covers three returned same-family samples and expires on a workspace or goal change',()=>{
  const {planner}=setup(),goal='G1@2',scope=rowAt(100).after;
  const evidence={};
  for(let n=100;n<=111;n++){const r=send(planner,rowAt(n),scan(n),goal);evidence[r.id]=r;}
  const monitor=id=>planner.monitor({verdict:'necessary_retry',reason:'Three independent samples for stability.',evidence_ids:[id]},evidence,goal);
  monitor('E111');
  for(let n=112;n<=114;n++){
    const call={name:'bash',arguments:{command:scan(n)},callId:'E'+n};
    assert.equal(planner.before(call,scope,goal),null);
    const row=send(planner,rowAt(n),scan(n),goal);evidence[row.id]=row;
  }
  assert.equal(planner.state.receiptGuard.retry,undefined);
  monitor('E114');assert.equal(planner.state.receiptGuard.retry.remaining,3);
  send(planner,rowAt(115),'ls','G2@1');assert.equal(planner.state.receiptGuard.retry,undefined);
  send(planner,rowAt(116),scan(116),goal);
  const retry={name:'bash',arguments:{command:scan(117)},callId:'E117'};
  assert.equal(planner.before(retry,scope,goal,{tool:'bash',arguments:retry.arguments,
    evidence_ids:['E112'],strategy_adjustment:'Check repeatability under the same inputs.'}),null);
  send(planner,{...rowAt(117),after:'sha256:'+'2'.repeat(64)},scan(117),goal);
  assert.equal(planner.state.receiptGuard.retry,undefined);
});
