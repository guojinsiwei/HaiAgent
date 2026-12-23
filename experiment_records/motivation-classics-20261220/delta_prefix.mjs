import {Delta} from './delta_driver.mjs';
import {readFileSync} from 'node:fs';
const {task,steps,history,reply,scheduled}=JSON.parse(readFileSync(0,'utf8'));
const d=new Delta(task);
for(const step of steps)d.replay(step.command,{output:step.output,returncode:step.returncode});
const count=d.p.state.reconnaissance.length;
let req=d.planning(),natural=!!req;
if(!req && scheduled){
 d.p.queue('initial',Object.keys(d.s.evidence));
 req=d.planning();
}
let accepted=null;
if(reply) {
 if(!req)throw Error('unexpected reply');
 accepted=d.acceptPlan(reply);
}
const messages=d.decorate(history);
console.log(JSON.stringify({request:req,accepted,natural,count,phase:d.p.state.phase,
 active:d.p.state.active,events:d.events(),messages}));
