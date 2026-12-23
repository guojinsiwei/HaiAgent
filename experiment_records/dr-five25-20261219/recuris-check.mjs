import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {readTransport} from './delta2_evo/infra/r3-receipts.mjs';
const [dir,experiment,task,arm,source]=process.argv.slice(2);
const read=f=>JSON.parse(readFileSync(join(dir,f)));
const pin=read('pair-identity.json'), state=read('recuris/state.json'),data=readTransport(dir,{requireHost:true});
const events=readFileSync(join(dir,'recuris/events.jsonl'),'utf8').trim().split(/\r?\n/).map(JSON.parse);
if(pin.source!==source||pin.method!=='recuris'||pin.experiment!==experiment||pin.task!==task||pin.arm!==arm||
   !data.ok||data.experiment!==experiment||data.arm!==arm||data.task!==task||!data.roles.solver||
   !data.roles.recuris_initialize||state.algorithm!=='recuris'||!state.initialized||state.faults.length||
   state.usage.nativeTools+state.usage.metadataTools>600||!events.some(e=>e.event==='pre_step_state')||
   data.versions.some(v=>v.returned!=='gpt-6.2-sol'||v.requested!=='gpt-6.2-sol'))
   throw Error('Unverified Recuris session or request receipts');
writeFileSync(join(dir,'pair-transport.json'),JSON.stringify(data),{flag:'wx',mode:0o600});
