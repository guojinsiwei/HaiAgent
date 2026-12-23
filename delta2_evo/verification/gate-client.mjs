// Offline integration client. Use the unmodified worker's local socket path
// adapter and settlement implementation, without loading the solver.
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {readFileSync} from 'node:fs';
import http from 'node:http';
import {createResponsesGuard,endpoint,model,gptRequestScope,readTransport} from '../infra/responses.mjs';

const [base,directory]=process.argv.slice(2);
const hook=registerHooks({resolve(name,ctx,next){
  if(name==='../host/solver.mjs'&&ctx.parentURL?.endsWith('/deployment/worker.mjs'))
    return {shortCircuit:true,url:'data:text/javascript,export function installSolver(){throw Error("offline")}'};
  return next(name,ctx);
}});
const {socketTransport}=await import('../deployment/worker.mjs');
hook.deregister();
const {ingress}=JSON.parse(readFileSync(base+'/config.json'));
const {budget,proxy}=socketTransport(ingress,base+'/gate.sock');
const original=http.request;
let confirmations=0;
http.request=(opts,callback)=>{
  assert.equal(opts.socketPath,base+'/gate.sock');
  if(opts.path!=='/settle'||++confirmations!==1)return original(opts,callback);
  // Lose exactly one local ACK after the real host accepted its usage.
  const req=original(opts,res=>{res.resume();req.emit('error',Error('lost local ACK'));});
  return req;
};
const guard=createResponsesGuard({directory,budget,proxy,ingress,key:'fixture',task:'test',arm:'parent',experiment:'offline'});
const response=await gptRequestScope.run({role:'solver',number:1},()=>guard(endpoint,{
  method:'POST',headers:{authorization:'Bearer fixture'},
  body:JSON.stringify({model,stream:true,max_output_tokens:128,tools:[{type:'function',name:'fake'}]})
}));
const body=await response.text();
assert.doesNotMatch(body,/discard/);
assert.equal(body.match(/event: response.output_item.done/g)?.length,1);
assert.equal(confirmations,3);
const r=readTransport(directory,{requireHost:true});
assert.deepEqual([r.ok,r.requests,r.retries,r.tokens],[true,2,1,68]);
