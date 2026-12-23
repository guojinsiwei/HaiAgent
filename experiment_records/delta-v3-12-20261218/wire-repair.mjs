// RelayCore only. Keep each paid POST on a fresh, pinned CONNECT tunnel.
// The outer Responses guard owns the 360 s idle deadline and the lease.
import {ProxyAgent, fetch as undiciFetch} from 'undici';
import {appendFileSync} from 'node:fs';
import {channel} from 'node:diagnostics_channel';
const endpoint='https://api-cn.relaycore.cn/v1/responses';
const fetchOther=globalThis.fetch;
const record=entry=>{
  if(process.env.PAIRED_AUDIT_DIR)
    appendFileSync(process.env.PAIRED_AUDIT_DIR+'/relay-wire.jsonl',JSON.stringify({time:Date.now(),...entry})+'\n');
};
const code=e=>[e?.cause?.cause?.code,e?.cause?.code,e?.code,e?.name]
  .find(x=>typeof x==='string'&&/^[A-Za-z0-9_]{1,60}$/.test(x))??'undisclosed';
channel('undici:client:connected').subscribe(({connectParams,socket})=>{
  if(connectParams.hostname==='api-cn.relaycore.cn'||socket.servername==='api-cn.relaycore.cn')
    record({event:'connected',alpn:socket.alpnProtocol,fresh:true});
});
channel('undici:request:error').subscribe(({request,error})=>{
  if(String(request.origin)==='https://api-cn.relaycore.cn')
    record({event:'wire_error',code:code(error),stage:'request_or_body'});
});
globalThis.fetch=async(input,init)=>{
  const url=typeof input==='string'?input:input instanceof URL?input.href:input.url;
  if(url!==endpoint)return fetchOther(input,init);
  if(!process.env.HTTPS_PROXY||!init?.signal)throw Error('guarded_proxy_required');
  // No shorter 300s undici timer competing with the outer per-byte watchdog.
  const dispatcher=new ProxyAgent({uri:process.env.HTTPS_PROXY,connections:1,
    headersTimeout:0,bodyTimeout:0,allowH2:true,
    requestTls:{allowH2:true,preferH2:true,ecdhCurve:'X25519:P-256'},
    h2Options:{pingInterval:10000}});
  const start=Date.now();
  try{
    const response=await undiciFetch(input,{...init,dispatcher,redirect:'error'});
    record({event:'headers',status:response.status,elapsed_ms:Date.now()-start});
    return response;
  }catch(error){
    record({event:'before_headers',code:code(error),elapsed_ms:Date.now()-start});
    throw error;
  }finally{
    // Graceful close lets the live body drain. Never replay a POST on another socket.
    void dispatcher.close().catch(error=>record({event:'close_error',code:code(error)}));
  }
};
