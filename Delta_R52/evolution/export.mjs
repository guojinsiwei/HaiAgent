// Pipe after the observation module (see export.ps1). The server runs Node in
// the pinned R5 directory. Emit only categorical features, flags and digests.
import {readFileSync, readdirSync} from 'node:fs';
import {reconnaissanceAction} from './frozen_delta/semantic-planner.mjs';

const parent='..';
const dirs=dir=>readdirSync(dir,{withFileTypes:true}).filter(x=>x.isDirectory()).map(x=>dir+'/'+x.name).sort();
const read=f=>JSON.parse(readFileSync(f));
const cases=dirs('./runs').map(d=>['r5',d.split('/').at(-1),d+'/delta/audit/kz']);
for(const d of dirs('../swev-delta-r51-20261215/runs'))cases.push(['r51',d.split('/').at(-1),d+'/delta/audit/kz']);
for(const root of dirs(parent).filter(x=>x.startsWith('../delta2-evo-pilot-20261214'))) {
  let trials;
  try {trials=dirs(root+'/study/results');} catch {continue;}
  for (const dir of trials) {
    let task;
    try {if(!read(dir+'/run.json').engineeringClean)continue;task=read(dir+'/official.json').id;} catch {continue;}
    if (/^(?:swegym|appworld):/u.test(task))cases.push(['pilot',task,dir+'/kz']);
  }
}
for(const [group,task,dir] of cases) {
  const files=readdirSync(dir).filter(n=>n.endsWith('.jsonl'));
  if(files.length!==1)throw Error('expected one journal');
  const bytes=readFileSync(dir+'/'+files[0],'utf8');
  const src=bytes.trim().split('\n').map(line=>JSON.parse(line));
  const ids=new Map(),actions=new Map(),events=[];
  let checks=0;
  const id=v=>digest(v).slice(0,20);
  for(const e of src){
    const tag=e.event;
    if(tag==='critic_review')checks+=e.receipts?.length??0;
    if(tag==='completion_intent')events.push({k:'completion'});
    if(tag==='completion_advisory' && e.steered)events.push({k:'advisory',checks});
    if(tag==='r5_review_advanced'||tag==='r5_recommendation')events.push({k:'intervention',tag});
    if(['outcome','background_job_evidence'].includes(tag)&&e.evidence){
      const r=e.evidence;
      const ro=r.tool==='bash' && reconnaissanceAction({name:'bash',arguments:{command:r.command??''}});
      ids.set(r.id,{feature:project(r,ro),call:id(r.callId)});
      if(r.jobStage)events.push({k:'job',stage:r.jobStage,call:id(r.callId)});
    }
    if(tag==='semantic_route_action'){
      const rev=events.findLast(x=>x.k==='select').revision;
      actions.set(id(e.callId),{revision:rev,route:e.route_id});
      events.push({k:'act',call:id(e.callId),route:e.route_id});
    }
    if(tag==='semantic_route_observation'){
      const r=ids.get(e.evidence_id);
      if(!r || (e.callId && id(e.callId)!==r.call))throw Error('unmatched receipt '+task);
      const bound=actions.get(r.call);
      if(!bound || bound.route!==e.route_id || e.revision!=null&&e.revision!==bound.revision)
        throw Error('unmatched route '+task);
      events.push({k:'obs',...r,revision:bound.revision});
      actions.delete(r.call);
    }
    if(tag==='semantic_planner_started')events.push({k:'plan',trigger:{kind:e.trigger.kind,evidence_ids:e.trigger.evidence_ids??[]}});
    if(tag==='semantic_route_selected'||tag==='semantic_route_switched')
      events.push({k:'select',revision:e.revision,route:e.to,from:e.from,source:e.source});
    if(tag==='semantic_planner_unavailable')events.push({k:'unavailable'});
    if(tag==='request_admitted' && e.role==='solver')events.push({k:'step'});
    if(tag==='monitor_review')events.push({k:'monitor',verdict:e.review.verdict,ids:e.review.evidence_ids??[]});
    if(tag==='r5_selection')events.push({k:'baseline',state:e.context});
  }
  console.log(JSON.stringify({group,task,journal:digest(bytes),events}));
}
