import {readFileSync,writeFileSync} from 'node:fs';
import {RouteEvolution} from '../src/route-evolution.mjs';
import {policy} from '../src/route-policy.mjs';
const path=f=>new URL('../records/'+f,import.meta.url);

// Stop at first changed decision. Outcome and downstream selections of the old
// behavior are not observations of the new policy.
export function replay(events) {
  const state={},log=[],pending=new Map();
  const controller=new RouteEvolution(state,policy,(event,info)=>log.push({event,...info}));
  let revision=0, route=null, count=0, checked=0;
  for(const e of events) {
    if(['semantic_route_selected','semantic_route_switched'].includes(e.event)){
      if(route){
        controller.review(e.trigger,revision,route,pending.size>0 || count!==state.turn.rows.length,false);
        if(log.at(-1)?.event==='r5_recommendation')
          return {checked,change:'preference',revision,decision:log.at(-1)};
      }
      revision=e.revision;route=e.to; count=0;
      controller.selected(e);
    }else if(e.event==='semantic_route_action'){
      pending.set(e.callId,{revision,route:e.route_id});count++;
    }else if(e.event==='semantic_route_observation'){
      const binding=pending.get(e.callId);
      if(!binding || e.row.callId!==e.callId)throw Error('unbound observation');
      pending.delete(e.callId);
      controller.receipt(binding,e.row);
      if(!pending.size) {
        checked++;
        if(controller.shouldReview(count,12,false))
          return {checked,change:'possible_advance',revision};
      }
    }
  }
  return {checked,change:null,updates:log.filter(e=>e.event==='r5_policy_update').length};
}
const results=JSON.parse(readFileSync(path('pilot.json'))).map(({task,events})=>({task,...replay(events)}));
writeFileSync(path('replay.json'), JSON.stringify(results,null,2)+'\n');
console.log(results.length,'traces',results.reduce((s,r)=>s+r.checked,0),'complete boundaries');
console.log(results.filter(r=>r.change || r.updates));
