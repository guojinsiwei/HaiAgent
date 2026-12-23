// Run from a staged R8 root. Inspect only R5.2 training journals, never commands,
// terminal checkpoints, official scores or held-out trajectories.
import {createHash} from 'node:crypto';
import {readFileSync, readdirSync, realpathSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const root=realpathSync(process.argv[2] ?? process.cwd());
const home=resolve(root,'..');
function requireThat(ok,why) { if (!ok) throw Error(why); }
function pinned(path,expected) {
  const b=readFileSync(path);
  requireThat(createHash('sha256').update(b).digest('hex')===expected,'pool source changed: '+path);
  return b;
}
// Use exactly the memory classifier used for the 696-point R7 replay, even if
// R8 installs a different planner or evidence projection.
const fixed=resolve(home,'delta-r71-20261216/frozen_delta');
const memoryPath=resolve(fixed,'memory.mjs'), semanticPath=resolve(fixed,'semantic.mjs');
pinned(memoryPath,'1f6d692ec808e661c9cbb6f96b96053197ecf1645177aeb361d45b8d4fa938a4');
pinned(semanticPath,'e4bb88caeeb5ec7f08f8f2fef0de53f1faff32efcf8f6f7605ef7206d4f3377b');
const {TaskMemory}=await import(pathToFileURL(memoryPath));
const {describe}=await import(pathToFileURL(semanticPath));
const {rows}=JSON.parse(pinned(resolve(root,'history-r6.json'),'79a290cb0892722c998e049462dd7d774b244b3b00c4c9d9632d874d219f895a'));

function review(p,prior,latest) {
  requireThat(latest && p.known_evidence_ids.every(id=>prior.has(id)) &&
    p.memories.every(m=>m.evidence_ids.every(id=>prior.has(id))),'nonhistorical reference');
  const evidence=Object.fromEntries(p.known_evidence_ids.map(id=>[id,prior.get(id)]));
  const memory=new TaskMemory({items:structuredClone(p.memories)});
  const scope=latest.after, dependencies=latest.dependenciesAfter ?? {};
  if (p.memories.some(m=>memory.applicability(m,scope,dependencies)!==m.applicability))return null;
  const state={scope,dependencies,evidence,evidenceNext:Number(latest.id.slice(1))+1,taskGoal:p.original_task};
  const planner={state:{routes:p.routes,active:p.active_route_id,taskModel:p.task_model,archive:p.recent_evictions}};
  const goals={state:{active:p.subgoals?.active,items:Object.fromEntries(
    (p.subgoals?.goals ?? []).map(g=>[g.id,{definition:{title:g.title}}]))}};
  return describe({full:{state,planner,goals,memory}}).features;
}

function screen(r,arm) {
  requireThat(r.path.startsWith('delta-r52-train-20261215-') && !r.path.includes('..'),'invalid path');
  const path=resolve(home,r.path,arm,'audit/kz'), dir=realpathSync(path);
  const recovered=r.path==='delta-r52-train-20261215-r3/recovery/6699bb5df2cddb9c' &&
    arm==='parent' && dir===resolve(home,'delta-r52-train-20261215-r2/runs/0007/6699bb5df2cddb9c/parent/audit/kz');
  requireThat(dir===path || recovered,'unexpected journal redirection');
  const logs=readdirSync(dir).filter(f=>f.endsWith('.jsonl'));
  requireThat(logs.length===1,'ambiguous journal');
  const prior=new Map(), counts={checked:0,skipped:0,applicable:0,recheck:0,rival:0};
  let latest;
  for(const line of readFileSync(resolve(dir,logs[0]),'utf8').split('\n')) {
    if(!line)continue;
    const e=JSON.parse(line);
    if(['outcome','background_job_evidence'].includes(e.event) && e.evidence) {
      latest=e.evidence; prior.set(latest.id,latest);
    }
    if(e.event!=='role_request'||e.role!=='semantic_planner'||e.payload.stage!=='route_review')continue;
    const view=review(e.payload,prior,latest);
    if(!view){counts.skipped++;continue;}
    counts.checked++;
    if(view.memory!=='none') {
      counts[view.memory]++;
      if(view.rival!=='none')counts.rival++;
    }
  }
  return counts;
}
const stats={};
for(const r of rows) {
  requireThat(r.split==='train' && r.status==='matched' && !stats[r.task],'invalid training index');
  stats[r.task]={parent:screen(r,'parent'),child:screen(r,'child')};
}
console.log(JSON.stringify(stats));
