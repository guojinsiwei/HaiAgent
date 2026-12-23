// Offline. All commands and role replies below are inert fixture strings.
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {RollDelta} from './roll_delta.mjs';

const driver = fileURLToPath(new URL('roll_delta.mjs', import.meta.url));
const scope = 'sha256:' + 'a'.repeat(64), changed = 'sha256:' + 'b'.repeat(64);
const goal = 'Preserve Unicode labels during a deep copy.';
const messages = [{role:'system',content:'mini'}, {role:'user',content:goal}];
const raw = ['cd /testbed && ls','grep label src.py | head','cat demo.py | tail',
  'python demo.py','python -m pytest -q'];
const natural = ['ls','pwd','cat src.py','grep label src.py','head demo.py'];
const result = (output, returncode=0) => ({output, returncode});
const receipt = (command, i) => ({command, result:result('数据 ' + i), scopeAfter:i < 2 ? scope : changed});
const init = {op:'init', goal, scope, prefix:raw.map(receipt)};
const turn = {op:'turn',messages};
const submit = {op:'before',command:'echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT',patch:'the patch'};
const plan = {task_model:{problem:'dtype loss',environment:'Python',unknowns:[]},
  new_routes:[{hypothesis:'cast in copy',mechanism:'trace a copied index',target:'index',
    steps:['inspect index','verify copy'],progress_signal:'preserved dtype',abandon_when:'type unchanged',
    evidence_ids:['E1'],evaluation:{suitability:0.8,disposition:'retain',reason:'observed',evidence_ids:['E1']}}],
  existing_evaluations:{},reason:'start with the index',evidence_ids:['E1']};
const reply = obj => ({reply:JSON.stringify(obj)});
const event = (packet, name) => packet.events.find(e => e.event === name);

function rpc(lines, fail=false) {
  const p = spawnSync(process.execPath, [driver], {encoding:'utf8', timeout:10000,
    input:lines.map(x=>JSON.stringify(x)).join('\n')+'\n'});
  assert.ifError(p.error);
  assert.equal(p.status, fail ? 1 : 0, p.stderr);
  const decode = s => s.trim() ? s.trim().split('\n').map(x=>JSON.parse(x)) : [];
  if (fail) return decode(p.stderr).at(-1);
  assert.equal(p.stderr, '');
  return decode(p.stdout);
}

test('scheduled plan keeps real scopes/receipts and admits the next non-read command', () => {
  const [ask, start, step, gate, observation, again] = rpc([init,reply(plan),turn,
    {op:'before',command:'python check.py'}, {op:'observe',result:result('OK'),scope:changed}, turn]);
  assert.equal(ask.kind, 'ask');
  assert.equal(ask.role, 'semantic_planner');
  assert.equal(ask.payload.stage,'initial_plan');
  assert.deepEqual(ask.payload.known_evidence_ids,['E1','E2','E3','E4','E5']);
  assert.equal(ask.payload.evidence.E3.before, scope);
  assert.equal(ask.payload.evidence.E3.after, changed);
  assert.equal(ask.payload.evidence.E4.before, changed);
  assert.match(ask.payload.evidence.E4.stdout,/数据 3/);
  assert.equal(start.phase, 'solving');
  assert.equal(start.active, 'D1');
  assert.deepEqual(event(start,'roll_initial_plan'), {event:'roll_initial_plan',
    natural:false, scheduled:true, accepted:true, error:null, prefix_tools:5, reconnaissance_count:0});
  assert.equal(start.events.filter(e=>e.event==='roll_prefix_receipt').length,5);
  assert.equal(step.kind, 'result');
  assert.deepEqual(step.messages[1],messages[1]);
  assert.match(step.messages[0].content, /^mini\nSemantic route mode/);
  assert.doesNotMatch(JSON.stringify(step.messages), /First gather/);
  assert.equal(gate.allowed,true);
  assert.equal(event(gate,'semantic_route_action').callId, 'mini-6');
  assert.equal(observation.id,'E6');
  assert.equal(event(observation,'semantic_route_observation').route_id,'D1');
  assert.equal(again.active,'D1');
});

test('natural plan is used once and bad replies leave normal degraded recovery available', () => {
  const [ask, start, step, gate] = rpc([{...init,prefix:natural.map(receipt)},
    {reply:'invalid'},turn,{op:'before',command:'python check.py'}]);
  assert.equal(ask.role, 'semantic_planner');
  const e = event(start,'roll_initial_plan');
  assert.equal(e.natural,true);
  assert.equal(e.scheduled,false);
  assert.equal(e.reconnaissance_count,3);
  assert.equal(e.accepted,false);
  assert.ok(e.error);
  assert.equal(event(start,'semantic_planner_unavailable').reason,e.error);
  assert.equal(step.phase,'degraded');
  assert.equal(gate.allowed,true);
});

test('Critic receives exact prose references and reports invalid references', () => {
  const review = {decision:'revise', checks:[], new_gaps:[{requirement_ref:'Q1',detail:'check copy'}]};
  const [ask,, , critic, gate,, second, bad] = rpc([init,reply(plan),turn,submit,reply(review),
    turn, submit, reply({...review,new_gaps:[{requirement_ref:'Q999'}]})]);
  assert.deepEqual(ask.payload.requirement_catalog,[]);
  assert.equal(critic.role,'critic');
  assert.equal(critic.payload.working_diff,'the patch');
  assert.deepEqual(critic.payload.requirement_catalog,[{id:'Q1',quote:goal,kind:'public_task'}]);
  assert.ok(gate.denied.includes(goal));
  assert.equal(event(gate,'critic_plan').round,1);
  assert.equal(second.role,'critic');
  assert.match(event(bad,'critic_invalid').error,/Unknown public requirement ID Q999/);
});

test('monitor and advisor retain their natural triggers and record parse failures', async () => {
  const d = new RollDelta(goal,scope);
  const failed = {command:'python probe.py',result:result('TypeError: crash',1),scopeAfter:changed};
  await d.resume([...natural.map(receipt),failed,failed,failed],async()=>JSON.stringify(plan));
  const asked = [];
  await d.review(async req=>{asked.push(req.role);return '{}';});
  assert.deepEqual(asked,['monitor','advisor']);
  const log = {events:d.events()};
  assert.ok(event(log,'monitor_invalid').error);
  assert.ok(event(log,'advisor_invalid').error);
});

test('frozen route window schedules further reviews without another forced plan', async () => {
  const d = new RollDelta(goal,scope);
  const planned = [];
  async function ask(req) {
    if (req.role==='monitor')
      return JSON.stringify({verdict:'progress',reason:'check observed',evidence_ids:['E10'],memories:[]});
    assert.equal(req.role,'semantic_planner');
    planned.push(req.payload.trigger.kind);
    if (planned.length===1) return JSON.stringify(plan);
    return JSON.stringify({new_routes:[],existing_evaluations:{D1:plan.new_routes[0].evaluation},
      evidence_ids:['E10'],reason:'continue'});
  }
  await d.resume(raw.map(receipt),ask);
  for (let i=0;i<12;i++) {
    assert.ok((await d.before('python check.py '+i,ask)).allowed);
    d.observe(d.current,result(String(i)),changed);
    d.current=null;
    await d.review(ask);
  }
  assert.deepEqual(planned,['initial','route_window']);
  assert.equal(d.p.state.revision,2);
});

test('malformed receipts, out-of-order messages and transport failures are fatal and recorded', () => {
  assert.match(rpc([{...init,prefix:init.prefix.slice(0,4)}],true).error,/five/);
  assert.match(rpc([{...init,prefix:[...init.prefix,{command:'pwd'}]}],true).error,/prefix index 5/);
  assert.match(rpc([init,reply(plan),{op:'observe'}],true).error,/without an allowed/);
  const e = rpc([init],true);
  assert.equal(e.event,'roll_driver_error');
  assert.equal(e.op,'init');
  assert.equal(e.role,'semantic_planner');
  assert.match(e.error,/missing role reply/);
});
