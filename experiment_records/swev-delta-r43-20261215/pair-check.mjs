// Reconcile the physical requests, including paid retries, against the host ledger.
import {readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {readTransport} from './delta2_evo/infra/responses.mjs';
import {trace} from './delta2_evo/evolution/receipts.mjs';
const [dir,experiment,task,arm,source]=process.argv.slice(2);
const pin=JSON.parse(readFileSync(join(dir,'pair-identity.json')));
const data=readTransport(dir,{requireHost:true});
const delta=arm==='delta';
if(!['delta','r43'].includes(arm)||pin.source!==source||pin.experiment!==experiment||pin.task!==task||pin.arm!==arm||
   pin.roleConfig.monitorEnabled!==delta||pin.roleConfig.criticEnabled!==true||!pin.roleConfig.semanticPlannerEnabled||
   !data.ok||data.experiment!==experiment||data.arm!==arm||data.task!==task||!data.roles.solver||
   (!delta&&data.roles.monitor)||data.versions.some(v=>v.returned!=='gpt-6.2-sol'))
   throw Error('Unverified arm, loaded profile or physical request ledger');
const kz=join(dir,'kz'),logs=readdirSync(kz).filter(n=>n.endsWith('.jsonl'));
if(logs.length!==1)throw Error('Expected single solver journal');
const rows=readFileSync(join(kz,logs[0]),'utf8').trim().split(/\r?\n/).map(JSON.parse);
if(!rows.some(r=>r.event==='created')||rows.some(r=>r.session!==rows[0].session))throw Error('Unexpected session');
if(!delta)trace(rows,pin);
writeFileSync(join(dir,'pair-transport.json'),JSON.stringify(data),{flag:'wx',mode:0o600});
