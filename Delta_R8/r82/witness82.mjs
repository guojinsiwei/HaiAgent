// Independent re-read of the original outcome, without emitting tool arguments or output.
import {readFileSync} from 'node:fs';
import {classify,token} from './frozen_delta/probe82.mjs';
const source=JSON.parse(readFileSync(0,'utf8'));
const {trial,contextHash,domain,rows,route,anchor,observation,callId,scope}=source;
const q={trial,contextHash,domain};
let hits=0;
for(const row of rows){
  if(row.semanticRoute!==route||!row.executed||row.jobStage||row.callId?.startsWith('kz-critic-')||
    row.callId?.startsWith('kz-rollback-')||row.before!==scope||row.after!==scope||
    +row.id.slice(1)<=+anchor.slice(1))throw Error('stale receipt');
  if(++hits>5)throw Error('expired check');
}
const last=rows.at(-1);
if(last.id!==observation || last.callId!==callId)throw Error('different action');
console.log(JSON.stringify({match:classify(q,last),tag:token(q)}));
