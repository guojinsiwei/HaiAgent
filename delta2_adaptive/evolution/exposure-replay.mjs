import fs from 'node:fs';
import path from 'node:path';
import {reviewTimingDecision} from '../src/review-timing.mjs';
import {policies} from './fork-selection.mjs';

const results=JSON.parse(fs.readFileSync(0,'utf8')).map(t=>{
  const first=new Map();
  let parity=0,defined=0;
  for(const e of t.events) {
    if(!e.route)continue;
    defined++;
    const rows=e.ids.map(id=>e.checks[id]?{...t.evidence[id],reviewChecks:e.checks[id]}:t.evidence[id]);
    const input={rows,route:e.route,actionsSinceReview:e.actions,window:e.window,unresolvedAction:e.unresolvedAction};
    const decide=k=>reviewTimingDecision({...input,policy:policies[k]});
    const fixed=decide('fixed');
    if(fixed.action!==e.action||fixed.reason!==e.reason)continue;
    parity++;
    const early=decide('early'),late=decide('late');
    if(early.action===fixed.action&&late.action===fixed.action)continue;
    if(!first.has(e.revision))first.set(e.revision,{revision:e.revision,clock:e.clock,actions:e.actions,eid:rows.at(-1)?.id,
      early:early.action!==fixed.action,late:late.action!==fixed.action,reason:early.reason});
  }
  const {events,evidence,...source}=t;
  return {...source,points:events.length,defined,parity,firstByObservedRoute:[...first.values()]};
});
fs.writeFileSync(path.join(process.argv[2],'exposure.json'),JSON.stringify(results,null,2)+'\n');
for(const r of results)console.log(r.task,r.points,r.defined,r.parity,JSON.stringify(r.firstByObservedRoute));
