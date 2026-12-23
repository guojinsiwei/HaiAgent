// Score-blind guard replay. It never executes logged text or calls the provider.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {resolve,sep} from 'node:path';
import {strict as assert} from 'node:assert';
import {signals} from '../workflow10.mjs';

const read=p=>JSON.parse(readFileSync(p));
const inventory=read('inventory11.json'), features=read('features11.json');
const {behavior,candidates:[program]}=read('evolved11.json');
assert.ok(program.rules.every(r=>r.when.every(k=>!['memory','rival'].includes(k))));
const base=resolve('..')+sep;
const stats={};
function add(name,task,rule){
  const s=stats[name]??={tools:0,anchors:0,rules:program.rules.map(()=>({hits:0,tasks:new Set()})),any:new Set()};
  s.tools++;
  if(rule===null)return;
  s.anchors++;
  if(rule<0)return;
  s.rules[rule].hits++;
  s.rules[rule].tasks.add(task);
  s.any.add(task);
}
assert.equal(inventory.rows.length,features.rows.length);
for(const [n,row] of inventory.rows.entries()){
  const meta=features.rows[n], paths=new Map();
  assert.equal(row.job,meta.job);
  const file=resolve('..',row.path);
  assert.ok(file.startsWith(base));
  const data=readFileSync(file);
  assert.equal(createHash('sha256').update(data).digest('hex'),row.sha);
  let count=0;
  for(const line of data.toString().split('\n')){
    if(!line.trim())continue;
    const e=JSON.parse(line), r=e.evidence;
    if(e.event!=='outcome'||r?.executed!==true||(r.jobStage!=null&&r.jobStage!=='final')||
      /^(kz-critic-|kz-rollback-)/.test(r.callId))continue;
    const shared=count++<meta.summary.prefix_tools;
    let rule=null;
    if(r.semanticRoute&&!r.jobStage){
      let tail=paths.get(r.semanticRoute)||[];
      tail=[...tail.slice(-4),r];
      paths.set(r.semanticRoute,tail);
      if(!shared&&r.taskSuccess!==true&&r.checkStatus!=='public_check_passed'){
        const flags=signals(tail,{routes:[],pending:null},[]);
        rule=program.rules.findIndex(z=>z.when.every(k=>flags.has(k)));
      }
    }
    if(!shared){
      add('all',row.task,rule);
      add(row.domain,row.task,rule);
      add(row.domain+'_'+row.score,row.task,rule);
    }
  }
  assert.equal(count,meta.summary.prefix_tools+meta.summary.tools);
}
assert.equal(stats.all.tools,features.stats.tools);
console.log(JSON.stringify({behavior,scope:'Recorded tools only. Excludes planner pending flags. Does not simulate cooldown, budget, new proposals or outcomes.',stats},
 (_,x)=>x instanceof Set?x.size:x,2));
