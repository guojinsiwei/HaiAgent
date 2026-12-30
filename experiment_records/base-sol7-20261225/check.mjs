import {readFileSync,writeFileSync} from 'node:fs';
import {readTransport} from '/EXAMPLE_WORKSPACE/dr-five25-20261219/five/delta2_evo/infra/r3-receipts.mjs';
const [dir]=process.argv.slice(2);
const read=f=>JSON.parse(readFileSync(dir+'/'+f));
const p=read('pair-identity.json'), j=read('../job.json'), t=readTransport(dir,{requireHost:true});
if(p.source!==j.source||p.memory!==false||p.method!=='base'||t.task!==j.task||t.experiment!==j.experiment||t.arm!==j.arm||!t.ok||!t.roles.solver||Object.keys(t.roles).some(k=>!['solver','compaction'].includes(k))||t.unsettled.length||!t.versions.length||t.versions.some(v=>v.requested!=='gpt-6.2-sol'||v.returned!==v.requested))throw Error('Incomplete base receipt');
writeFileSync(dir+'/pair-transport.json',JSON.stringify(t),{flag:'wx'});
