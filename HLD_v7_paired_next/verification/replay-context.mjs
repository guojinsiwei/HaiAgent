// Read-only replay on the archive host. Arguments: paired-traces.json and the completed eight-task root.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import path from 'node:path';
import {updatePendingSnapshot} from '../src/plugin.mjs';

const read=f=>JSON.parse(readFileSync(f,'utf8'));
const audit=read(process.argv[2]),root=process.argv[3];
const h=read(path.join(root,'health.json'));
assert.equal(h.state,'finished');
const rows=[];
for(const job of h.rows){
  const parent=audit.pairs[job.task],jobdir=path.join(root,'jobs',job.job);
  const trials=readdirSync(jobdir,{withFileTypes:true}).filter(x=>x.isDirectory());
  assert.equal(trials.length,1);
  for(const [arm,trial] of Object.entries({parent:parent.new.trial,v7:parent.v7.trial,discarded:path.join(jobdir,trials[0].name)})){
    const sessions=path.join(trial,'agent/live/dsh-home/sessions/--app--');
    const files=readdirSync(sessions,{withFileTypes:true}).filter(x=>x.isDirectory());
    assert.equal(files.length,1);
    const file=path.join(sessions,files[0].name,'session.v4.jsonl.zstd');
    const records=execFileSync('zstd',['-dc',file],{maxBuffer:256*1024*1024}).toString('utf8').trim().split('\n');
    let previous=null,updates=0,merged=0,originalBytes=0,removedBytes=0;
    for(const line of records){
      const event=JSON.parse(line),m=event.data;
      if(event.type==='step/start'){previous=null;continue;}
      if(event.type!=='user/message')continue;
      if(m.source?.kind==='kz-state-update'){
        updates++;
        const text=m.content[0].text;
        const separator=text.indexOf('\n');
        const after=text.slice(separator+1);
        assert.ok(separator>0 && JSON.parse(after));
        const before=previous?.source?.sections?.find(s=>s.name==='kz:evidence')?.text;
        const rewritten=typeof before==='string'&&updatePendingSnapshot(previous,before,after);
        const bytes=Buffer.byteLength(text);
        originalBytes+=bytes;
        if(rewritten){
          assert.deepEqual(rewritten.source.sections.filter(s=>s.name!=='kz:evidence'),previous.source.sections.filter(s=>s.name!=='kz:evidence'));
          assert.equal(rewritten.source.sections.find(s=>s.name==='kz:evidence').text,after);
          assert.equal(rewritten.id,previous.id);
          const delta=bytes+Buffer.byteLength(previous.content[0].text)-Buffer.byteLength(rewritten.content[0].text);
          assert.ok(delta>0);
          removedBytes+=delta;merged++;
        }
      }
      previous=m;
    }
    rows.push({task:job.task,arm,updates,merged,remaining:updates-merged,original_update_bytes:originalBytes,removed_text_bytes:removedBytes,session_sha256:createHash('sha256').update(readFileSync(file)).digest('hex')});
  }
}
assert.equal(rows.length,24);
console.log(JSON.stringify(rows));
