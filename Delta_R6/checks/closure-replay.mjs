// Pipe to node --input-type=module from the R6.1 staging root. No commands,
// environment reconstruction, model or official scorer. E11–E13 are historical.
import {readFileSync,readdirSync} from 'node:fs';
import assert from 'node:assert/strict';
import {SemanticPlanner} from './frozen_delta/semantic-planner.mjs';
import {parseRoleOutput} from './frozen_delta/roles.mjs';
import {r6AcceptPlan} from './plan_contract.mjs';
import {reviewOpportunity,afterReview,reviewAdvice} from './frozen_delta/decision.mjs';
process.env.HLD_PLANNER_PROTOCOL='3';
const root='../delta-r6-g2-validation-20261216/runs/4f16c413d177e457/child/audit/kz/';
const logs=readFileSync(root+readdirSync(root).find(s=>s.endsWith('.jsonl')),'utf8').trim().split('\n').map(JSON.parse);
const turns=logs.filter(e=>e.event==='role_request' && e.role==='semantic_planner');
const answer=i=>parseRoleOutput(logs.find(e=>e.event==='role_response' && e.sessionId===turns[i].sessionId).output);
const planner=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticMaxRoutes:12,
  semanticPlannerCooldown:4,semanticRouteWindow:12});
const state={evidence:{},critic:{rounds:0},evidenceNext:1}, e={full:{planner,state},policy:{state:{}}};
const log=[],emit=(event,detail)=>log.push({event,...detail});
const data=logs.filter(e=>e.event==='outcome').map(e=>e.evidence);
function step(i){
  const row=structuredClone(data[i-1]);
  assert.equal(row.id,'E'+i);
  state.evidence[row.id]=row;
  state.evidenceNext=i+1;
  state.scope=row.after;
  if(i<=3)return;
  planner.dispatch({callId:row.callId,name:row.tool,arguments:{command:row.command}});
  planner.observe(row);
  log.push(...planner.drain().filter(e=>e.event.startsWith('r6_review_')));
}
for(let i=1;i<=3;i++)step(i);
planner.queue('initial',['E1','E2','E3']);
planner.started(3);
planner.accept(answer(0),state.evidence,3);
const kinds=JSON.parse(readFileSync('review-initial.json')).rules.swegym;
planner.state.trainingDecision={review:true,action:'native',reviewKinds:kinds};
for(let i=4;i<=10;i++)step(i);
planner.tick(e.policy,state.evidence,[],10,false);
assert.ok(reviewOpportunity(e,10,false,emit));
assert.equal(planner.state.pending.r6_anchor,'E10');
planner.started(10);
const a=turns[1].payload;
r6AcceptPlan(planner,answer(1),{...a.evidence,...a.control_events},10,emit);
afterReview(e,emit);
const message=reviewAdvice(e,emit);
assert.ok(message && !reviewAdvice(e,emit));
step(11);
assert.equal(log.filter(r=>r.event==='r6_review_feedback').length,0); // still repeating
step(12);
step(13);
assert.equal(log.filter(r=>r.event==='r6_review_executed' && r.evidence_id==='E11').length,1);
assert.equal(log.filter(r=>r.event==='r6_review_feedback').length,1);
console.log(JSON.stringify({historical:true,paid:0,tools_executed:0,advice_chars:message.length,
  events:log.map(({event,kind,anchor,evidence_id,action,signal})=>({event,kind,anchor,evidence_id,action,signal}))}));
