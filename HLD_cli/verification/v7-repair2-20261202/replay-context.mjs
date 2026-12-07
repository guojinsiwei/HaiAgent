import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {FullTask} from '../../src/full-task.mjs';
import {Policy} from '../../src/policy.mjs';
import {buildContext} from '../../src/structured-context.mjs';
const corpus=fileURLToPath(new URL('../recent-trajectory-audit-20261202/corpus/',import.meta.url));
const manifest=JSON.parse(fs.readFileSync(path.join(corpus,'manifest.json'),'utf8'));
const rows=manifest.trials.filter(t=>t.kind==='jobs'&&t.row?.arm==='hld-new').map(trial=>{
  const dir=path.join(corpus,trial.relative,'agent/live/kz');
  const cp=fs.readdirSync(dir).filter(f=>f.endsWith('.json')).map(f=>JSON.parse(fs.readFileSync(path.join(dir,f),'utf8'))).find(x=>x.full);
  const config={semanticPlannerEnabled:true,shellReceipts:true},task=new FullTask(config,cp.full),policy=new Policy(config,cp.state);
  const panel=buildContext(task,policy,8000,2000);
  return {task:trial.task,checkpoint:trial.relative,chars:panel.text.length,evidence:panel.result.evidence.map(r=>r.id),
    memories:panel.result.memories.map(r=>r.id),exploration:panel.result.exploration?.results??[],open_gaps:task.completion.open().length,
    original_task_unchanged:JSON.stringify(panel.result.task.canonicalInstruction)===JSON.stringify(cp.full.taskInstruction),
    fits_budget:panel.text.length<=8000};
});
const sourceHashes=Object.fromEntries(['structured-context.mjs','compact-roles.mjs','compaction-request.mjs'].map(name=>[name,createHash('sha256').update(fs.readFileSync(new URL('../../src/'+name,import.meta.url))).digest('hex')]));
fs.writeFileSync(new URL('context-replay.json',import.meta.url),JSON.stringify({remote_model_calls:0,method:'Real saved final states projected through production buildContext; commands not replayed',sourceHashes,rows},null,2)+'\n');
console.log(JSON.stringify(rows.map(({task,chars,evidence,fits_budget})=>({task,chars,evidence,fits_budget}))));
