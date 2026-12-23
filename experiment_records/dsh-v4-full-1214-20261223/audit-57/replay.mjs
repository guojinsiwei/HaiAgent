// Offline only. Reads the minimized, local audit snapshot. Never imports a worker.
import {readFileSync,writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
import {SemanticPlanner,normalizePlanV3} from '../../../Delta_v4/src/semantic-planner.mjs';
import {parseRoleOutput} from '../../../Delta_v4/src/roles.mjs';
process.env.HLD_PLANNER_PROTOCOL='3';
const input=JSON.parse(gunzipSync(Buffer.from(readFileSync('inputs.gz.b64','ascii'),'base64')));
const cut='2026-12-23T02:50:44.892Z';
const results=[];
const norm=s=>s?.trim().toLowerCase().replace(/\s+/gu,' ');
const sig=r=>JSON.stringify([norm(r.hypothesis),norm(r.mechanism)]);
const axes=['hypothesis','mechanism','target'];
for (const [path,r] of Object.entries(input.attempts)) {
 const e=r.events;
 let req,logical,resp,status;
 for (let i=0;i<e.length;i++) {
  const x=e[i];
  if(x.time>cut)continue;
  // The failed transaction may also switch to a previously ranked route.
  if(x.event==='role_request'){req=x;resp=null;logical=null;status=null;}
  if(x.event==='request_admitted'&&x.role==='semantic_planner')logical=x.usage.requests;
  if(x.event==='role_response')resp=x;
  if(x.event==='role_output_status')status=x;
  if(!['semantic_plan_accepted','semantic_planner_unavailable'].includes(x.event))continue;
  const bad=x.event==='semantic_planner_unavailable',p=req.payload;
  const phys=r.physical.filter(y=>y.logical===logical&&y.event!=='start');
  const tx=e.filter(z=>z.commitSeq===x.commitSeq);
  const move=tx.find(z=>z.source)??e.slice(0,i).reverse().find(z=>z.source&&z.line>req.line);
  assert.equal(phys.length,1);
  const h=phys[0];
  assert(r.ledger.some(y=>y.logical===logical&&y.uid===h.uid));
  assert.equal(h.role,'semantic_planner');
  if(resp)assert.equal(resp.sessionId,req.sessionId);
  if(bad)assert(tx.some(y=>y.event==='semantic_plan_failed'&&y.error===x.reason));
  const a={path,task:h.task,logical,uid:h.uid,http:h.http,tokens:h.tokens,time:x.time,line:x.line,reqLine:req.line,replyLine:resp?.line,commit:x.commitSeq,status:status.status,reason:x.reason??'accepted',kind:p.trigger.kind,old:p.active_route_id,active:x.active,source:move?.source??'keep',bad,abandon_in_prompt:req.abandon_in_prompt};
  if(!bad)assert(move?.source==='planner'&&move.to===x.active);
  results.push(a);
  const valid=new Set([...p.known_evidence_ids,...p.control_events]);
  const supplied=Object.fromEntries([...valid].map(k=>[k,{}]));
  // Evaluate accepted replies too, with the archive from before the decision.
  const before=e.slice(0,i).filter(z=>z.event==='semantic_route_evicted'&&z.line<req.line).slice(-64).map(z=>z.route);
  const state={routes:p.routes,active:p.active_route_id,archive:before,pending:p.trigger,nextRouteId:Number(p.next_route_id.slice(1))};
  function simulate(ans,ids=supplied){
   const pl=new SemanticPlanner({semanticMaxRoutes:p.route_window_capacity,semanticPlannerEnabled:true,explorationEnabled:true});
   Object.assign(pl.state,structuredClone(state));
   try{pl.accept(ans,ids,0);return {accepted:pl.state.active};}
   catch(err){return {error:err.message};}
  }
  if(resp){
   let v;
   try{v=parseRoleOutput(resp.output);}catch(err){a.parse=err.message;}
   const sim=v?simulate(v):{error:a.parse};
   a.replayed=sim.error??sim.accepted;
   a.match=bad?sim.error===x.reason:sim.accepted===x.active;
   assert(a.match);
   if(v&&bad){
    const b=normalizePlanV3(v,state);
    a.count=v.new_routes.length;
    a.sel=b.selected_route_id;
    const known=[...p.routes,...before];
    const winner=[...p.routes,...b.routes].find(z=>z.id===a.sel);
    const old=p.routes.find(z=>z.id===p.active_route_id);
    a.axis=b.contrast?.dimension??null;
    a.hasReason=!!b.contrast?.reason?.trim();
    a.changed=old?axes.filter(k=>norm(old[k])!==norm(winner[k])):[];
    a.missing=b.routes.map(z=>[...axes,'progress_signal','abandon_when'].filter(k=>typeof z[k]!=='string'||!z[k].trim()));
    const refs=[...b.evidence_ids,...b.routes.flatMap(z=>z.evidence_ids??[]),...b.evaluations.flatMap(z=>z.evidence_ids??[])];
    a.unknown=[...new Set(refs.filter(z=>!valid.has(z)))];
    a.visible=a.unknown.map(id=>[id,Object.keys(req.visible).filter(k=>req.visible[k].includes(id))]);
    a.former=a.unknown.filter(id=>e.slice(0,i).some(y=>y.event==='role_request'&&y.payload.known_evidence_ids.includes(id)||y.event==='semantic_route_observation'&&y.evidence_id===id));
    if(a.unknown.length&&a.former.length===a.unknown.length)
      a.historical=simulate(v,{...supplied,...Object.fromEntries(a.former.map(id=>[id,{}]))});
    a.dups=[];
    for(const [j,z] of b.routes.entries()){
     const match=known.find(t=>sig(t)===sig(z));
     if(match)a.dups.push({index:j,match:match.id,location:p.routes.includes(match)?'routes':before.includes(match)?'archive':'same_reply',sameTarget:norm(z.target)===norm(match.target),sameSteps:JSON.stringify(z.steps)===JSON.stringify(match.steps),sameActive:match.id===p.active_route_id,winner:a.sel===z.id,score:z.evaluation?.suitability,visible:[...p.routes,...p.recent_evictions].some(t=>t.id===match.id)});
     known.push(z);
    }
    if(v.new_routes.length===2)a.reverse=simulate({...v,new_routes:[...v.new_routes].reverse()});
    if(a.dups.length){
     const others=v.new_routes.filter((_,j)=>!a.dups.some(t=>t.index===j));
     a.dropDupe=simulate({...v,new_routes:others});
    }
   }
  }else assert.equal(h.http,502);
  if(bad){
   const pl=new SemanticPlanner({semanticMaxRoutes:p.route_window_capacity});
   Object.assign(pl.state,structuredClone(state));pl.unavailable(x.reason,0);
   assert.equal(pl.state.active,x.active);assert.equal(pl.state.phase,x.fallback);
   const after=e.slice(i+1);
   const nextEvent=after.find(z=>['semantic_route_action','semantic_route_switched','semantic_route_selected'].includes(z.event));
   a.dispatched=nextEvent?.event==='semantic_route_action'&&nextEvent.route_id===x.active;
   const idx=after.findIndex(z=>z.event==='semantic_plan_accepted');
   const seg=idx<0?after:after.slice(0,idx);
   const next=after.find(z=>z.event==='role_request');
   a.nextPlan=next?.time;
   a.nextAccepted=idx>=0?after[idx].time:null;
   a.nextAction=after.find(z=>z.event==='semantic_route_action')?.time;
   a.actions=seg.filter(z=>z.event==='semantic_route_action').length;
   a.observations=seg.filter(z=>z.event==='semantic_route_observation'&&z.complete).length;
   a.controls=seg.filter(z=>z.event==='completion_review_deferred').map(z=>[z.status,z.time]);
   a.interruption=r.interruption?.error;
   a.score=r.official?.score;
  }
 }
}
results.sort((a,b)=>a.time.localeCompare(b.time));
assert.equal(results.length,180);assert.equal(results.filter(x=>x.bad).length,57);
writeFileSync('analysis.json',JSON.stringify(results,null,1));
console.log(input.asof,results.length,'outcomes checked');
