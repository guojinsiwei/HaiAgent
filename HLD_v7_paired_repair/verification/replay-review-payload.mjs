import assert from 'node:assert/strict';
import {readFile,readdir} from 'node:fs/promises';
import path from 'node:path';
import {reviewEvidence} from '../src/appworld-review.mjs';

// Replay actual pre-submission evidence payloads. Only count serialized
// characters; no tokenizer, serving cache or model is simulated.
const jobs=process.argv[2];
if(!jobs)throw Error('Supply the archived jobs directory');
const rows=[];
for(const job of (await readdir(jobs)).filter(name=>name.startsWith('tb2-iteration-hld-new-')).sort()){
  const [trial]=await readdir(path.join(jobs,job));
  const dir=path.join(jobs,job,trial,'agent','live','kz');
  const [journal]=(await readdir(dir)).filter(name=>name.endsWith('.jsonl'));
  const events=(await readFile(path.join(dir,journal),'utf8')).trim().split(/\r?\n/).map(JSON.parse);
  const plans=events.filter(e=>e.event==='role_request' && e.role==='critic' && e.payload.stage==='plan_checks');
  let charactersRemoved=0,duplicateCommands=0;
  for(const {payload} of plans){
    const input=payload.exact_commands;
    const compact=reviewEvidence({evidence:Object.fromEntries(input.map(r=>[r.id,r]))});
    assert.deepEqual(input.map(r=>r.id),compact.map(r=>r.id));
    const replay=input.map((original,i)=>{
      const projected={...original};
      if(!Object.hasOwn(compact[i],'command') && Object.hasOwn(original,'command')){
        assert.equal(original.command,original.arguments.command);
        delete projected.command;
        duplicateCommands++;
      }
      return projected;
    });
    charactersRemoved+=JSON.stringify(input).length-JSON.stringify(replay).length;
  }
  rows.push({task:job.slice('tb2-iteration-hld-new-'.length),plans:plans.length,duplicateCommands,charactersRemoved});
}
assert.equal(rows.length,10);
console.log(JSON.stringify({unit:'JavaScript string length after JSON serialization',rows},null,2));
