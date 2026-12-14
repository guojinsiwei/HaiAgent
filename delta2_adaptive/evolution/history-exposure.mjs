import fs from 'node:fs';
import path from 'node:path';
import {gunzipSync} from 'node:zlib';
import {reviewTimingDecision} from '../src/review-timing.mjs';
import {policies} from './fork-selection.mjs';

const expected=new Map(['result','additional'].flatMap(group=>
  JSON.parse(fs.readFileSync(new URL('../verification/timing-replay-'+group+'.json',import.meta.url))).tasks)
  .map(x=>[x.task,x.sha256]));
const reports=[];
for(const line of fs.readFileSync(0,'utf8').trim().split('\n')) {
  const trial=JSON.parse(gunzipSync(Buffer.from(line.trim(),'base64')));
  if(trial.completeCampaigns)continue;
  if(expected.get(trial.task)!==trial.sha256)throw Error('Unknown diagnostic journal '+trial.task);
  expected.delete(trial.task);
  const evidence=new Map(),first=new Map();
  let route,revision=0,definition,actions=0,activeCalls=new Set(),rows=[],pending,points=0;
  for(const e of trial.events) {
    if(['semantic_route_selected','semantic_route_switched','semantic_planner_unavailable'].includes(e.event)){
      route=e.to??e.active;revision=e.revision??revision;definition=null;
      actions=0;activeCalls.clear();rows=[];pending=null;
    }
    if(e.routeDefinition)definition=e.routeDefinition;
    if(e.evidence?.id)evidence.set(e.evidence.id,e.evidence);
    if(e.event==='semantic_route_action'&&e.route_id===route){actions++;activeCalls.add(e.callId);}
    if(e.event==='semantic_route_observation'&&e.route_id===route){
      const row=evidence.get(e.evidence_id);
      // Legacy observations carry only the evidence ID. The preceding native
      // receipt owns the original call ID, including for background jobs.
      if(!row?.callId)throw Error('Missing receipt binding for '+trial.task+'/'+e.evidence_id);
      if((!row.jobStage||row.jobStage==='final')&&activeCalls.delete(row.callId)){
        rows.push(row);
        if(rows.length>64)rows.shift();
      }
    }
    if(e.event==='semantic_replan_queued'||e.event==='semantic_planner_started')pending=e.kind;
    if(e.event!=='pre_step_context_update'||pending||!actions||!definition)continue;
    points++;
    const inputs={rows,route:definition,unresolvedAction:activeCalls.size>0,actionsSinceReview:actions,window:trial.window};
    const decide=k=>reviewTimingDecision({...inputs,policy:policies[k]});
    const fixed=decide('fixed'),early=decide('early'),late=decide('late');
    if(!first.has(revision)&&(fixed.action!==early.action||fixed.action!==late.action)){
      first.set(revision,{revision,actions,eid:rows.at(-1)?.id,early:fixed.action!==early.action,late:fixed.action!==late.action,reason:early.reason});
    }
  }
  reports.push({campaign:trial.campaign,task:trial.task,sha256:trial.sha256,points,firstByObservedRoute:[...first.values()]});
}
if(expected.size)throw Error('Missing diagnostic sources');
fs.writeFileSync(path.join(process.argv[2],'history-exposure.json'),JSON.stringify(reports,null,2)+'\n');
console.log('points',reports.reduce((s,r)=>s+r.points,0),'tasks',reports.length);
for(const r of reports.filter(r=>r.firstByObservedRoute.length))console.log(r.task,r.firstByObservedRoute);
