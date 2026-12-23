// One observation per kind per trajectory. The following receipts are labels
// only. Never expose future outcomes or identifiers to exploration at runtime.
import {readFileSync as load,readdirSync} from 'node:fs';
import {project} from './frozen_delta/route-observation.mjs';
import {reconnaissanceAction} from './frozen_delta/semantic-planner.mjs';
import {pattern,inspectionTail} from './closure.mjs';

function screen(file,afterAdvisory=false) {
  const found=new Map(),state={evidence:{}};
  let route,revision,rows=[],repair=false;
  for(const line of load(file,'utf8').split('\n')){
    if(!line || !/r5_selection|critic_plan_registered|completion_advisory|outcome|r51_opportunity|train_decision/.test(line))continue;
    const z=JSON.parse(line);
    if(z.event==='r5_selection'){route=z.route;revision=z.revision;rows=[];}
    if(z.event==='critic_plan_registered')repair=true;
    if(z.event==='completion_advisory'){
      state.submissionAdvisory={nextEvidence:state.evidenceNext};
      if(afterAdvisory)repair=false;
      for(const q of found.values())q.done=true;
    }
    if(z.event==='outcome'){
      const raw=z.evidence;
      if(!raw)continue;
      state.evidenceNext=Number(raw.id.slice(1))+1;
      if(!route || route!==raw.semanticRoute)continue;
      const obs=project(raw,raw.tool==='bash' && reconnaissanceAction({name:'bash',arguments:{command:raw.command}}));
      for(const q of found.values()){
        if(q.revision!==revision || q.future.length>=3 || q.done)continue;
        const last=inspectionTail({route,rows:[obs]},{evidence:{[raw.id]:raw},scope:state.scope})[0];
        // Changes of scope, different tests and edits end this read-only episode.
        if(!last){q.done=true;continue;}
        q.future.push(q.before.includes(last.signature));
      }
      state.evidence[raw.id]=raw;state.scope=raw.after;rows.push(obs);
    }
    if(repair || (afterAdvisory && !state.submissionAdvisory) ||
       z.event!=='r51_opportunity' || z.decision!=='continue' ||
       z.reason!=='normal' || z.count!==rows.length || z.revision!==revision ||
       z.route!==route || rows.length<4 || rows.length>=12)continue;
    const hit=pattern(inspectionTail({route,rows},state));
    if(hit && !found.has(hit.kind))found.set(hit.kind,{kind:hit.kind,revision,anchor:rows.at(-1).id,
      before:hit.rows.map(r=>r.signature),future:[]});
  }
  return [...found.values()].map(({kind,revision,anchor,future})=>({kind,revision,anchor,repeat:future.some(Boolean)}));
}

const data=JSON.parse(load('history-r6.json')),rows=[];
for(const r of data.rows)for(const arm of ['parent','child']){
  if(r.split!=='train'||r.status!=='matched'||!/^delta-r52-train-20261215-/.test(r.path)||r.path.includes('..'))throw Error('invalid training origin');
  const dir='../'+r.path+'/'+arm+'/audit/kz/',f=readdirSync(dir).filter(s=>s.endsWith('.jsonl'));
  if(f.length!==1)throw Error('ambiguous session');
  rows.push({task:r.task,arm,hits:screen(dir+f[0],process.argv.includes('--post-advisory'))});
}
console.log(JSON.stringify(rows));
