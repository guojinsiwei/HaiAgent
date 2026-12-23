// Run from the deployed R7 root with assets/node/bin/node checks-memory/replay_memory.mjs
// or pass the absolute path to that directory as argv[2]. Stdout is aggregate JSON only.
// The route_review role_request is the *pre-answer* view of the historical planner.
// Use only that view and earlier receipts. Never open the end-of-session checkpoint.
import {createHash} from 'node:crypto';
import {readFileSync, readdirSync, realpathSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {describe, instruction} from './semantic.mjs';

const root = realpathSync(process.argv[2] ?? process.cwd());
const hash = data => createHash('sha256').update(data).digest('hex');
const expect = (x, reason) => { if (!x) throw Error(reason); };
const history = readFileSync(join(root, 'history-r6.json'));
const source = join(root, 'frozen_delta/memory.mjs');
const model = hash(readFileSync(source));
expect(hash(history)==='79a290cb0892722c998e049462dd7d774b244b3b00c4c9d9632d874d219f895a', 'unexpected history');
expect(model==='1f6d692ec808e661c9cbb6f96b96053197ecf1645177aeb361d45b8d4fa938a4', 'unexpected TaskMemory');
const {TaskMemory} = await import(pathToFileURL(source));
const {rows} = JSON.parse(history);
expect(rows.length===134 && new Set(rows.map(t=>t.task)).size===rows.length, 'invalid task set');
const counters = {all:{},appworld:{},swegym:{}};
const inc = (stats, key, n=1) => { stats[key] = (stats[key] ?? 0) + n; };

function view(p, prior, latest, count) {
  count('reviews');
  count('plannerOfferedMemories', p.memories.length);
  if (p.memories.length) count('reviewsWithPlannerMemory');
  const current = p.routes.find(r=>r.id===p.active_route_id);
  expect(current && latest && p.known_evidence_ids.every(id=>prior.has(id)), 'incomplete context');
  const evidence = Object.fromEntries(p.known_evidence_ids.map(id=>[id,prior.get(id)]));
  // Recover only the memory objects actually supplied to this review. The host
  // preselects up to four, so this cannot measure the recall of a full eight-item panel.
  const memory = new TaskMemory({items:structuredClone(p.memories)});
  const scope = latest.after, deps = latest.dependenciesAfter ?? {};
  const stale = p.memories.filter(m=>memory.applicability(m,scope,deps)!==m.applicability);
  if (stale.length) {
    count('skippedApplicabilityMismatch');
    count('mismatchedItems',stale.length);
    return false;
  }
  expect(p.memories.every(m=>m.evidence_ids.every(id=>prior.has(id))), 'future memory');
  count('checkedReviews');
  if (!scope?.startsWith('sha256:')) count('unknownWorkspace');
  const state = {taskGoal:p.original_task,scope,dependencies:deps,evidence,
    evidenceNext:Number(latest.id.slice(1))+1};
  const planner = {state:{routes:p.routes,active:p.active_route_id,taskModel:p.task_model,
    archive:p.recent_evictions}};
  const goals = {state:{active:p.subgoals?.active,items:Object.fromEntries(
    (p.subgoals?.goals ?? []).map(g=>[g.id,{definition:{title:g.title}}]))}};
  let recalled;
  const adapter = {recall(...args) { return recalled = memory.recall(...args); }};
  const full = {state,planner,goals,memory:adapter};
  const ctx = describe({full});
  const without = describe({full:{...full,memory:new TaskMemory()}});
  expect(without.features.memory==='none' && !without.memories.length,'memory ablation');
  const rejected = new Set((current.memory_use ?? []).filter(x=>x.decision==='reject').map(x=>x.id));
  const recheck = new Set((current.memory_use ?? []).filter(x=>x.decision==='recheck').map(x=>x.id));
  count('recalledItems',recalled.length);
  count('recalledRejections',recalled.filter(m=>rejected.has(m.id)).length);
  count('recalledNotSelected',recalled.length-ctx.memories.length);
  count('declaredRejections',rejected.size);
  for (const m of ctx.memories) {
    const item = recalled.find(x=>x.id===m.id);
    expect(item && !rejected.has(m.id),'rejected or ungrounded memory');
    const support = item.evidence_ids.every(id=>evidence[id]?.complete && !evidence[id].nativeToolError);
    if (m.decision==='apply') {
      expect(item.current && support && !recheck.has(m.id),'unsafe reuse');
      count('applyItems');
    } else {
      expect(m.decision==='recheck','unknown decision');
      count('recheckItems');
      count(!item.current ? 'recheckStale' : !support ? 'recheckMissingSupport' : 'recheckPlanner');
    }
  }
  count('feature_'+ctx.features.memory);
  if (ctx.memories.length) {
    const message = instruction(ctx,'contrast');
    expect(message!==instruction(without,'contrast') && message.includes(ctx.memories[0].id),
           'unchanged Contrast instruction');
    count('contrastChanged');
    if (ctx.rival) count('withMemoryAndRival');
    if (ctx.memories.some(m=>m.decision==='recheck') && ctx.memories.some(m=>m.decision==='apply'))
      count('bothDecisionsAvailable');
    return true;
  }
  return false;
}

for (const r of rows) {
  expect(r.status==='matched' && r.split==='train' && ['swegym','appworld'].includes(r.domain),
         'training boundary');
  const count = (key,n=1) => { inc(counters.all,key,n); inc(counters[r.domain],key,n); };
  count('tasks');
  let taskHit = false;
  for (const arm of ['parent','child']) {
    const original = resolve(root,'..',r.path,arm,'audit/kz');
    const dir = realpathSync(original);
    // One recovered child was paired with the original settled R2 parent.
    const recovered = r.path==='delta-r52-train-20261215-r3/recovery/6699bb5df2cddb9c' &&
      arm==='parent' && dir===resolve(root,'../delta-r52-train-20261215-r2/runs/0007/6699bb5df2cddb9c/parent/audit/kz');
    expect((original===dir || recovered) && r.path.startsWith('delta-r52-train-20261215-'),'journal root');
    const logs = readdirSync(dir).filter(x=>x.endsWith('.jsonl'));
    expect(logs.length===1,'ambiguous journal');
    const prior = new Map();
    let latest, hit = false;
    for (const line of readFileSync(join(dir,logs[0]),'utf8').split('\n')) {
      if (!line) continue;
      const e = JSON.parse(line);
      if (['outcome','background_job_evidence'].includes(e.event) && e.evidence) {
        latest=e.evidence;
        prior.set(latest.id,latest);
      }
      if (e.event==='role_request' && e.role==='semantic_planner' && e.payload.stage==='route_review') {
        if (view(e.payload,prior,latest,count)) hit=true;
      }
    }
    count('trajectories');
    if (hit) { count('trajectoriesWithSelection'); taskHit=true; }
  }
  if (taskHit) count('tasksWithSelection');
}
console.log(JSON.stringify({
  source:'R5.2 train matched, pre-answer route_review payload plus earlier tool receipts',
  scope:'Rerank planner-visible memory only. Skip inconsistent dependency snapshots. No final checkpoint, tool, model, grade or post-review response.',
  measurement:'Contrast instruction differs after removing the supplied memory items. This measures projection coverage only.',
  sha256:{history:hash(history),taskMemory:model,semantic:hash(readFileSync(new URL('./semantic.mjs',import.meta.url))),
    replay:hash(readFileSync(new URL(import.meta.url)))},...counters
},null,2));
