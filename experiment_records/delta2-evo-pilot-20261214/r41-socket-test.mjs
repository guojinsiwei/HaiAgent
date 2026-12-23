import {registerHooks} from 'node:module';
import {createServer} from 'node:http';
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {writeFileSync} from 'node:fs';
import {createResponsesGuard,gptRequestScope,model,endpoint} from './delta2_evo/infra/responses.mjs';
// Exercise the unmodified worker transport in a network-free test container.
// Capture its configured proxy in place of registering a real agent.
const hook=registerHooks({resolve(name,ctx,next){
  if(name==='../host/solver.mjs' && ctx.parentURL?.endsWith('/deployment/worker.mjs'))
    return {shortCircuit:true,url:'data:text/javascript,export function installSolver(ctx,c){ctx.proxy=c.proxy}'};
  return next(name,ctx);
}});
const worker=await import('./delta2_evo/deployment/worker.mjs');
hook.deregister();
const peer='192.0.2.1';
const ingress={endpoint,peer,host:new URL(endpoint).hostname,fallback:false,utc:new Date().toISOString(),
  tls:'TLSv1.3',http_head:404,origins:['https://ipinfo.io/'+peer+'/json','https://ipwho.is/'+peer]
    .map(source=>({source,country:'CN',city:'Guangzhou'}))};
writeFileSync('/run/evo/config.json',JSON.stringify({job:{},ingress}));
const ctx={}; await worker.apply(ctx);
for(const mode of ['idle','cancel','complete']){
  let posts=0;const closed=Promise.withResolvers(),received=Promise.withResolvers();
  const server=createServer((req,res)=>{
    posts++;
    req.resume();
    res.on('close',closed.resolve);
    res.writeHead(200,{'content-type':'text/event-stream'});
    res.write('data: '+JSON.stringify({type:'response.created',response:{id:'r',model}})+'\n\n');
    received.resolve();
    if(mode==='complete') {
      let n=0;
      const pulse=setInterval(()=>{
        if(++n<7)res.write(': still receiving\n\n');
        else{
          clearInterval(pulse);
          res.end('data: '+JSON.stringify({type:'response.completed',response:{id:'r',model,status:'completed',output:[],
            usage:{input_tokens:10,output_tokens:3,total_tokens:13}}})+'\n\n');
        }
      },60);
    }
  });
  server.listen('/run/evo/gate.sock');await once(server,'listening');
  try{
    const charges=[],controller=new AbortController();
    const guard=createResponsesGuard({ingress,proxy:ctx.proxy,key:'mock',directory:'/tmp/'+mode,task:'sim',experiment:'offline',arm:'control',idleMs:220,
      budget:{reserve:async()=>'sim',settle:async(k,u)=>charges.push(u)}});
    const pending=gptRequestScope.run({role:'semantic_planner',number:1},()=>guard(endpoint,{
      method:'POST',signal:controller.signal,headers:{authorization:'Bearer mock'},
      body:JSON.stringify({model,stream:true,max_output_tokens:100,input:[]})}));
    await received.promise;
    if(mode==='cancel')setTimeout(()=>controller.abort(),25);
    if(mode==='complete')assert.ok((await pending).ok);
    else await assert.rejects(pending,mode==='idle'?/gpt_stream_idle_timeout/:/gpt_caller_cancelled/);
    await closed.promise;assert.equal(posts,1);
    assert.equal(charges.length,1);
    if(mode==='complete')assert.equal(charges[0].output_tokens,3);
    else assert.equal(charges[0],null);
    console.log('PASS',mode,'socket closed, one POST');
  }finally{server.close();await once(server,'close');}
}
