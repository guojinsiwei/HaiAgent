import {readFileSync} from 'node:fs';
import http from 'node:http';
import {Readable} from 'node:stream';
import {randomUUID} from 'node:crypto';
import {installSolver} from '../host/solver.mjs';
export const name='evo-runner';
export const inject=['llm','tools','systemPrompt'];
// /settle is a local, idempotent acknowledgement. Never resend /model here.
export async function settleLocal(send,lease,usage) {
  if(!usage)throw Error('usage_unavailable');
  const body=JSON.stringify({lease,usage});
  for(let attempt=0;attempt<2;attempt++) {
    let r;
    try {
      r=await send('/settle',body,'',AbortSignal.timeout(15000));
      await r.text();
    } catch(error) {
      if(attempt||r?.ok===false)throw error;
      continue;
    }
    if(!r.ok)throw Error('settlement rejected');
    return;
  }
}
export function socketTransport(ingress,socketPath) {
  const budget={
    reserve:async()=>randomUUID(),
    settle:(lease,usage)=>settleLocal(send,lease,usage)
  };
  const send=(path,body,lease='',signal)=>new Promise((resolve,reject)=>{
    const q=http.request({socketPath,path,method:'POST',signal,
      headers:{'content-length':Buffer.byteLength(body),'X-Lease':lease}},res=>{
        resolve(new Response(Readable.toWeb(res),{status:res.statusCode,headers:res.headers}));
      });
    q.on('error',reject);
    q.end(body);
  });
  const proxy={endpoint:ingress.endpoint,peer:ingress.peer,fallback:false,
    post:({body,lease,signal})=>send('/model',body,lease,signal)};
  return {budget,proxy};
}
export async function apply(ctx) {
  const {job,ingress}=JSON.parse(readFileSync('/run/evo/config.json'));
  const {budget,proxy}=socketTransport(ingress,'/run/evo/gate.sock');
  await installSolver(ctx,{job,workspace:process.cwd(),directory:'/audit',
    taskInstructionPath:'EVO_TASK.md',evoPolicy:'/run/evo/policy.json',
    key:'local-socket-only',budget,proxy,ingress});
}
