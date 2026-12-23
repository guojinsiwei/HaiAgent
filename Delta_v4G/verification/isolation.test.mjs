import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import test from 'node:test';

const read=name=>readFileSync(new URL(name,import.meta.url),'utf8');
const hash=data=>createHash('sha256').update(data).digest('hex');
const base=name=>read('../../Delta_v4/src/'+name);
const next=name=>read('../src/'+name);
const lock=read('../../experiment_records/dv4-five25-20261219/source.json');
const changes=new Set(['full-integration.mjs','plugin.mjs','full-task.mjs','subgoals.mjs','subgoal-controller.mjs','working-goals.mjs','verification-identity.mjs']);
test('The v4 experiment pin is authoritative. Modules outside the goals integration are byte-identical',()=>{
  assert.equal(hash(lock),'d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea');
  for(const [name,digest] of Object.entries(JSON.parse(lock))){
    assert.equal(hash(base(name)),digest,name);
    if(!changes.has(name))assert.equal(hash(next(name)),digest,name);
  }
});
test('V4 stopping hook, Critic prompt, decisions and repair instructions are unchanged',()=>{
  const after=(text,part)=>{assert.ok(text.includes(part),part);return text.slice(text.indexOf(part));};
  const n='full-integration.mjs',g='working-goals.mjs';
  const marker="ctx.on('agent/turn-stopping'";
  assert.equal(hash(after(next(n),marker)),hash(after(base(n),marker)));
  assert.equal(hash(after(next(g),'export function reviewGoals')),hash(after(base(g),'export function reviewGoals')));
  assert.equal(next(g).split('\n').find(x=>x.startsWith('export const CHECK_GOALS')),base(g).split('\n').find(x=>x.startsWith('export const CHECK_GOALS')));
  assert.doesNotMatch(next(n),/contrast-review|assessPlan|goal_review_binding|contrast_required|implementation_missing/);
  assert.doesNotMatch(next('subgoals.mjs'),/bindReviewed/);
});
