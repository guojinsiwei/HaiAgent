// Retrospective screening only. Logs don't include every temporary scheduler guard.
import {readFileSync as load,readdirSync} from 'node:fs';
import {project} from './frozen_delta/route-observation.mjs';
import {reviewOpportunity} from './frozen_delta/decision.mjs';
const hits=[],stages={},registered=JSON.parse(load('replayed.json')).items;
let checked=0,arms=0;
for(const r of JSON.parse(load("history-r6.json")).rows)for(const arm of ['parent','child']){
  const a='../'+r.path+'/'+arm+'/audit/kz/',log=load(a+readdirSync(a).find(y=>y.endsWith('jsonl')),'utf8');
  let rev=0,route,rows=[],f={evidence:{},critic:{}},reported=false,last;
  arms++;
  for(const line of log.split('\n')){
    if(!line)continue;
    const z=JSON.parse(line);
    if(z.event==='r5_selection'){rev=z.revision;route=z.route;rows=[];}
    if(z.event==='critic_plan_registered')f.critic.rounds=1;
    if(z.event==='outcome'){
      const raw=z.evidence;last=raw.id;
      f.evidence[raw.id]=raw;f.evidenceNext=Number(raw.id.slice(1))+1;f.scope=raw.after;
      if(raw.semanticRoute===route&&route)rows.push(project(raw,false));
    }
    if(z.event!=='r51_opportunity'||z.decision!=='continue'||z.reason!=='normal'||
       z.count!==rows.length||z.revision!==rev||z.route!==route||rows.length<4||rows.length>=12||
       rows.at(-1).id!==last||reported)continue;
    checked++;
    const turn={rows,revision:rev,route,count:rows.length};
    const p={enabled:true,state:{active:route,revision:rev,r5:{turn},phase:'solving',trainingDecision:{review:true},lastAttemptClock:null,history:[]},
      active:()=>({executions:rows.length,reviewed_at:0}),pendingActions:()=>false,queue(k){this.state.pending={kind:k}}};
    reviewOpportunity({full:{state:f,planner:p}},rows.length,false,(n,data)=>{
      if(n!=='r6_review_requested')return;
      reported=true;
      hits.push({task:r.task,arm,revision:rev,reason:data.reason,period:data.period,ids:data.evidence_ids,
        in_trial:registered.some(i=>i.task===r.task&&i.review)});
      stages[r.domain]=(stages[r.domain]??0)+1;
    });
  }
}
console.log(JSON.stringify({arms,checked,stages,hits}));
