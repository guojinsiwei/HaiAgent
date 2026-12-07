import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {scratchFollowup} from '../src/diagnostic-feedback.mjs';

const {rows} = JSON.parse(gunzipSync(readFileSync(new URL('fixtures/paired-prefix-receipts.json.gz',import.meta.url))));
const callFor = row => ({name:row.tool,callId:row.callId,arguments:{command:row.command}});
function replay(source, change = () => {}) {
  const task = new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy = new Policy();
  for (const [index, archived] of source.entries()) {
    const row = structuredClone(archived);
    change(row, index);
    const call = callFor(row);
    task.state.evidenceNext = Number(row.id.slice(1));
    task.planner.dispatch(call);
    task.observe(call,row,row.before,row.after,row.dependenciesBefore,row.dependenciesAfter,policy,row.id);
  }
  return {task, policy};
}

test('archived widening comparisons deliver the public metric/repair handoff after E130 despite an unknown global fingerprint', () => {
  const {task, policy} = replay(rows.slice(0,6));
  assert.deepEqual(task.planner.view().route_check.evidence_ids,['E128','E129','E130']);
  assert.match(task.planner.view().route_check.next_check,/regenerate the output/);
  assert.equal(task.state.notices.filter(x=>x.includes('expanding prefix')).length,1);
  assert.ok(JSON.stringify(task.panel(policy)).includes('E128'));
  assert.equal(scratchFollowup(task,callFor(rows[5]),rows[5].after), null);
});

test('E130 handoff and E131 intervention both carry full-comparison integrity and scoring instructions', () => {
  const {task,policy}=replay(rows.slice(0,4));
  task.planner.state.phase='active';
  const row=rows[4];
  task.state.dependencies=row.dependenciesBefore;
  const decision=task.before(callFor(row),policy,row.before);
  const guidance=task.planner.view().route_check.next_check;
  assert.equal(decision.reason,'expanding_prefix_comparison');
  assert.ok(decision.instruction.includes(guidance));
  for (const instruction of [/shape, exact sample counts and legal value ranges/,/never silently truncate/,/malformed, fix the producer/,
    /publicly defined metric/,/formula is unspecified, label any estimate a proxy/,/already misses the target, edit the producer/,
    /regenerate the output, and repeat that measurement/]) assert.match(guidance,instruction);
});

test('changed inputs, changing discrepancy, advancing offsets, equal content and partial receipts do not generate a repair handoff', () => {
  for (const change of [
    (r,i) => { r.dependenciesAfter['image.ppm'] = 'file:'+String(i).repeat(64); },
    r => { delete r.dependenciesBefore['image.ppm']; },
    (r,i) => { r.stdout = r.stdout.replace('159 197 255','line'+i); },
    (r,i) => { r.command = r.command.replaceAll("'1,", "'"+(2+i)+","); },
    r => { const first=r.stdout.split('\n---\n')[0]; r.stdout = first+'\n---\n'+first; },
    r => { r.complete=false; },
    r => { r.command += '; echo done'; },
  ]) {
    const {task} = replay(rows.slice(0,6),change);
    assert.ok(!task.planner.view().route_check);
    assert.equal(task.state.notices.length,0);
  }
});

test('renamed historical Python probes with identical outputs prompt a new check and leave intentional reruns available', () => {
  const scripts=rows.slice(100);
  const {task} = replay(scripts);
  assert.deepEqual(task.planner.view().pending.evidence_ids,['E231','E232','E233']);
  assert.ok(task.state.notices.some(x=>x.includes('side effect')));
  const next = callFor(scripts.at(-1));
  next.arguments.command = next.arguments.command.replaceAll('rows6.py','rows7.py');
  assert.equal(scratchFollowup(task,next,scripts.at(-1).after),null);
  const varying = replay(scripts,(r,i)=>{r.command=r.command.replace('range(0,h,100)','range(0,h,'+(i+1)+')')+'\n# measurement '+i;});
  assert.ok(!varying.task.state.notices.some(x=>x.includes('side effect')));
});

test('the full archived hundred calls go through admission and only admitted tool receipts update state', t => {
  const {task,policy}=replay([]);
  task.planner.state.phase='active';
  const accepted=[], redirected=[];
  for (const row of rows.slice(0,100)) {
    const call=callFor(row);
    task.state.dependencies=row.dependenciesBefore;
    const decision=task.before(call,policy,row.before);
    if(!decision.allowed) {
      assert.equal(decision.reason,'expanding_prefix_comparison');
      assert.equal(decision.displayed_line,4);
      assert.match(decision.observed_excerpts[0],/^159 197 255/);
      assert.match(decision.observed_excerpts[1],/^127 25/);
      redirected.push(row.id);
      continue;
    }
    accepted.push(row.id);
    task.state.evidenceNext=Number(row.id.slice(1));
    task.planner.dispatch(call);
    task.observe(call,row,row.before,row.after,row.dependenciesBefore,row.dependenciesAfter,policy,row.id);
  }
  assert.equal(redirected[0],'E131');
  assert.equal(accepted.length+redirected.length,100);
  assert.equal(task.state.observed,accepted.length);
  assert.ok(redirected.length>=2 && accepted.length>50);
  t.diagnostic('archived prefix proposals: '+accepted.length+' admitted; '+redirected.length+' redirected');
});

test('same request, cited sampling, target edits, full metrics, targeted ranges and changed files remain available', () => {
  function setup() {
    const {task,policy}=replay(rows.slice(0,4));
    task.planner.state.phase='active';
    const r=rows[4], call=callFor(r), before=c=>task.before(c,policy,r.before);
    task.state.dependencies=r.dependenciesBefore;
    return {task,policy,call,before};
  }
  {
    const {call,before}=setup();
    assert.equal(before(call).reason,'expanding_prefix_comparison');
    assert.equal(before(call).allowed,true);
  }
  {
    const {call,before,policy}=setup();
    policy.propose({tool:'bash',arguments:call.arguments,evidence_ids:['E130'],strategy_adjustment:'Test whether the sampled rows change near the next row boundary.'},{visibleEvidence:['E130']});
    assert.equal(before(call).allowed,true);
  }
  for(const command of ['python3 /tmp/sim.py',rows[4].command.replaceAll("'1,12p'","'10,12p'"),rows[4].command.replaceAll("'1,12p'","'1,50p'")]) {
    const {call,before}=setup();call.arguments={command};
    assert.equal(before(call).allowed,true);
  }
  {
    const {call,before,task}=setup();
    task.state.dependencies={...task.state.dependencies,'image.ppm':'file:'+'1'.repeat(64)};
    assert.equal(before(call).allowed,true);
    assert.equal(before({...call,name:'edit',arguments:{file_path:'/app/example.c',old_string:'x',new_string:'y'}}).allowed,true);
  }
});
