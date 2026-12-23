import fs from 'node:fs';
import http2 from 'node:http2';
import http from 'node:http';
import net from 'node:net';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {guardedResponses,endpoint,model} from './relay-gpt-responses.mjs';
const listen=s=>new Promise(resolve=>s.listen(0,'127.0.0.1',resolve));
const tls=http2.createSecureServer({key:fs.readFileSync('test.key'),cert:fs.readFileSync('test.pem')});
let tunnels=0,posts=0,mode;
tls.on('stream',async(stream,h)=>{
  stream.on('error',()=>{});
  assert.equal(h[':method'],'POST');posts++;
  stream.resume();
  if(mode==='early'){stream.session.destroy();return;}
  stream.respond({':status':200,'content-type':'text/event-stream'});
  stream.write(': ping\n\n');
  if(mode==='cut'){await delay(15);stream.session.destroy();return;}
  if(mode==='stall')return;
  for(let i=0;i<4;i++){await delay(95);if(stream.destroyed)return;stream.write(': ping\n\n');}
  const response={id:'resp_1',model,status:'completed',output:[],usage:{input_tokens:4,output_tokens:3,total_tokens:7}};
  stream.end('data: '+JSON.stringify({type:'response.completed',response})+'\n\n');
});
await listen(tls);
const proxy=http.createServer();
proxy.on('connect',(req,s,head)=>{
  assert.equal(req.url,'api-cn.relaycore.cn:443');tunnels++;
  const u=net.connect(tls.address().port,'127.0.0.1',()=>{
    s.write('HTTP/1.1 200 Connection Established\r\n\r\n');if(head.length)u.write(head);
    s.pipe(u).pipe(s);
  });
  for(const sock of [s,u])sock.on('error',()=>{s.destroy();u.destroy()});
});
await listen(proxy);
process.env.HTTPS_PROXY='http://127.0.0.1:'+proxy.address().port;
process.env.PAIRED_AUDIT_DIR=process.cwd();
await import('./relay-h2.mjs');
let n=0;const settled=[];
const guarded=idleMs=>guardedResponses(globalThis.fetch,{directory:process.cwd(),key:'fixture',idleMs,
  budget:{reserve:async()=>String(++n),settle:async(id,u)=>{settled.push(u);if(!u)throw Error('usage_unavailable')}}});
const request=f=>f(endpoint,{method:'POST',headers:{authorization:'Bearer fixture'},body:JSON.stringify({model,stream:true,max_output_tokens:100})});
try{
  mode='ok';const good=guarded(280);
  for(let i=0;i<2;i++)assert.match(await (await request(good)).text(),/response.completed/);
  for(mode of ['early','cut','stall']){
    const f=guarded(170);
    await assert.rejects(request(f),mode==='stall'?/idle_timeout/:/transport_error|missing_final_receipt/);
    await assert.rejects(request(f),/admission_closed/);
    assert.equal(settled.at(-1),null);
  }
  assert.equal(tunnels,5);assert.equal(posts,5);assert.equal(n,5);assert.equal(settled.length,5);
  assert.equal(settled.filter(Boolean).length,2);
  console.log(JSON.stringify({tunnels,posts,known:2,unknown:3,replays:0,paid:0}));process.exit(0);
}catch(e){console.error(e);process.exit(1)}
