import {readFileSync} from 'node:fs';
import {contextOf} from './context.mjs';
import {createHash} from 'node:crypto';
const digest=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex');
import {normalizePlanV3} from './frozen_delta/semantic-planner.mjs';

function parseFork(path) {
  const t=JSON.parse(readFileSync(path)), s=t.state, last=t.tape.at(-1);
  if(last.role!=='semantic_planner'||s.revision!==1||t.arm!=='parent'||
      digest(t.tape)!==t.prefix_sha256||digest(s)!==t.state_sha256)throw Error('prefix corruption '+path);
  const completed=last.body.split(/\r?\n/).filter(l=>l.startsWith('data:')&&l.includes('"response.completed"'))
    .map(l=>JSON.parse(l.slice(5))).filter(v=>v.type==='response.completed');
  if(completed.length!==1)throw Error('SSE boundary');
  const raw=completed[0].response.output.filter(o=>o.type==='message')
    .flatMap(o=>o.content).map(c=>c.text??'').join('').trim();
  const plan=normalizePlanV3(JSON.parse(raw), {routes:[],nextRouteId:1,archive:[]});
  const route=plan.routes.find(r=>r.id===s.active);
  if(!route)throw Error('active route');
  route.evaluation=plan.evaluations.find(r=>r.route_id===s.active);
  return contextOf(plan.task_model,route,s.observations);
}
console.log(JSON.stringify(JSON.parse(readFileSync(0,'utf8')).map(parseFork)));
