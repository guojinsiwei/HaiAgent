// Buffer and validate each response; never expose partial tool calls to DSH.
import fs from 'node:fs';
import {SpendingClient,usageFromSSE,totalUsage} from './spending-client.mjs';
import {decodeSSE,validateMessages} from './messages-protocol.mjs';

const safeCode=value=>String(value?.error?.code??value?.error?.type??value?.code??'').replace(/[^a-zA-Z0-9_-]/g,'').slice(0,100);
export function classify(status,value) {
  const error=value?.error??value??{},code=String(error.code??error.type??'').toUpperCase();
  if(['QUOTA','INSUFFICIENT_QUOTA','QUOTA_EXCEEDED','INSUFFICIENT_BALANCE'].includes(code)||String(error.message??'').toLowerCase().includes('no usable token plan quota'))return 'quota';
  if(['600003','CONTENT_FILTER','CONTENT_FILTERED','CONTENT_POLICY_VIOLATION'].includes(code))return 'refusal';
  if([401,402,403].includes(status))return 'credentials';
  if([408,429].includes(status)||status>=500)return 'temporary';
  if(status>=400)return 'invalid_request';
  return 'other';
}
export const completeSSE=text=>validateMessages(text).complete;

// Called only after the strict SSE validator rejects tool JSON. Keep the
// malformed content private and never pass a reconstructed argument to DSH.
function invalidToolBlock(events) {
  const blocks=new Map();
  for(const event of events) {
    if(event.type==='content_block_start' && event.content_block?.type==='tool_use')
      blocks.set(event.index,{name:event.content_block.name,json:''});
    const block=blocks.get(event.index);
    if(!block)continue;
    if(event.type==='content_block_delta' && event.delta?.type==='input_json_delta')
      block.json+=event.delta.partial_json;
    if(event.type!=='content_block_stop' || !block.json)continue;
    let issue,position=null;
    try {
      const value=JSON.parse(block.json);
      if(value!==null && typeof value==='object' && !Array.isArray(value))continue;
      issue='expected_object';
    } catch(error) {
      const message=error.message;
      issue=/escape/i.test(message)?'invalid_escape':/control character/i.test(message)?'literal_control_character':
        /unterminated|end of JSON/i.test(message)?'incomplete_json':'json_syntax';
      const offset=message.match(/\bposition (\d+)\b/i);
      if(offset)position=Number(offset[1]);
    }
    return {index:event.index,name:block.name,issue,position};
  }
  return null;
}

export function guardedFetch(nativeFetch,{directory,clock=Date.now,sleep=ms=>new Promise(r=>setTimeout(r,ms)),budget=new SpendingClient(),timeoutMs=360000,idleTimeoutMs=90000,maxAttempts=3,maxResponseBytes=16*1024*1024}) {
  let held=null,retryAt=0,relayRecoveryUsed=false;
  if(!Number.isInteger(maxAttempts)||maxAttempts<1||maxAttempts>3)throw Error('invalid_transport_attempt_limit');
  fs.mkdirSync(directory,{recursive:true});
  const file=directory+'/provider-state.json';
  const record=event=>fs.appendFileSync(directory+'/provider-events.jsonl',JSON.stringify({time:clock()/1000,...event})+'\n');
  const save=value=>{const tmp=file+'.'+process.pid+'.tmp';fs.writeFileSync(tmp,JSON.stringify(value));fs.renameSync(tmp,file);};
  const hold=(kind,reason,extra={})=>{
    held=kind;save({kind,reason,...extra,updated_utc:new Date(clock()).toISOString()});
    fs.writeFileSync(directory+'/provider-stop.json',JSON.stringify({kind,reason}));
  };
  const stopBudget=error=>{
    // Preserve the primary provider error; accounting stop is recorded separately.
    if(!held)hold('budget',error.message);
    fs.writeFileSync(directory+'/budget-stop.json',JSON.stringify({reason:error.message}));
    throw Object.assign(Error('Campaign spending stopped: '+error.message),{code:'CAMPAIGN_BUDGET_STOP'});
  };
  const settle=async(lease,usage)=>{
    record({event:'settlement_attempt',lease,tokens:totalUsage(usage),usage_known:totalUsage(usage)!==null});
    try{await budget.settle(lease,usage);record({event:'settlement_accepted',lease});}catch(error){stopBudget(error);}
  };
  const latch=async kind=>{
    try{await budget.halt?.('provider_'+kind);}catch(error){stopBudget(error);}
  };
  const fail=async(kind,reason)=>{
    hold(kind,reason);
    await latch(kind);
    throw Object.assign(Error('Provider unavailable: '+reason),{code:'PROVIDER_UNAVAILABLE'});
  };
  const retainUnknown=async lease=>{
    record({event:'settlement_attempt',lease,tokens:null,usage_known:false});
    try{await budget.settle(lease,null);}catch(error){if(error.message!=='usage_unavailable')stopBudget(error);}
    record({event:'uncertain_transport_retained',lease});
  };
  const bounded=async(promise,milliseconds,controller,reason)=>{
    let timer;
    try{return await Promise.race([promise,new Promise((_,reject)=>{
      timer=setTimeout(()=>{const error=Object.assign(Error(reason),{code:'PROVIDER_IDLE_TIMEOUT'});controller.abort(error);reject(error);},milliseconds);
    })]);}finally{clearTimeout(timer);}
  };
  return async(input,init)=>{
    const url=typeof input==='string'?input:input instanceof URL?input.href:input.url;
    if(url!==(process.env.DSH_EXPECT_ENDPOINT??'https://api.taotoken.net/token/v1/messages'))return nativeFetch(input,init);
    if(held)throw Object.assign(Error('Provider unavailable: '+held),{code:'PROVIDER_UNAVAILABLE'});
    let requestInit=init,jsonCorrections=0;
    for(let attempt=0;attempt<maxAttempts;attempt++) {
      if(retryAt>clock())await sleep(retryAt-clock());
      if(held)throw Object.assign(Error('Provider unavailable: '+held),{code:'PROVIDER_UNAVAILABLE'});
      if(init?.signal?.aborted)throw init.signal.reason;
      let lease;try{lease=await budget.reserve(url,requestInit);}catch(error){stopBudget(error);}
      record({event:'request',lease,attempt});
      let response,text,size=0,phase='request';
      const started=clock();
      const controller=new AbortController();
      const abort=()=>controller.abort(init.signal.reason);
      init?.signal?.addEventListener('abort',abort,{once:true});
      const timer=setTimeout(()=>controller.abort(Error('provider_request_deadline')),timeoutMs);
      try {
        response=await bounded(nativeFetch(input,{...requestInit,signal:controller.signal}),Math.min(timeoutMs,idleTimeoutMs),controller,'provider_header_idle_timeout');
        phase='body';const reader=response.body?.getReader(),chunks=[];
        if(reader)while(true) {
          const {done,value}=await bounded(reader.read(),Math.max(1,Math.min(idleTimeoutMs,timeoutMs-(clock()-started))),controller,'provider_body_idle_timeout');if(done)break;
          size+=value.byteLength;
          if(size>maxResponseBytes){await reader.cancel();throw Error('response_size_limit');}
          chunks.push(Buffer.from(value));
          // Messages streams may remain open after the final event. A complete,
          // validated message is sufficient; never wait for an idle TCP close.
          if(Buffer.from(value).includes('message_stop')){
            const candidate=Buffer.concat(chunks).toString('utf8');
            if(validateMessages(candidate).complete&&usageFromSSE(candidate)!==null){
              void reader.cancel().catch(()=>{});break;
            }
          }
        }
        text=Buffer.concat(chunks).toString('utf8');
        // The provider may split the final blank line into the following chunk.
        // Our complete-message validator accepts EOF; DSH's SSE parser requires
        // a terminated event. Preserve all data and supply that framing boundary.
        if(response.headers.get('content-type')?.includes('text/event-stream')&&validateMessages(text).complete&&!/\r?\n\r?\n$/.test(text))text+='\n\n';
      } catch(error) {
        const code=v=>typeof v==='string'?v.replace(/[^a-zA-Z0-9_-]/g,'').slice(0,80):null;
        const errorCode=code(error.code),causeCode=code(error.cause?.code);
        record({event:'transport_error',lease,error_type:error.name,error_code:errorCode,cause_type:error.cause?.name??null,cause_code:causeCode,phase,http_status:response?.status??null,body_bytes:size,elapsed_ms:clock()-started,deadline:controller.signal.aborted});
        const permanent=[errorCode,causeCode].some(c=>c&&(/CERT|TLS|SSL|INVALID/.test(c)))||error.message==='response_size_limit'||init?.signal?.aborted;
        // Notify the host immediately, even while this request has a retry left.
        // The scheduler can stop admitting new tasks during an upstream outage.
        await latch('transport');
        await retainUnknown(lease);
        if(!permanent && attempt+1<maxAttempts) {
          record({event:'transport_recovery',lease,attempt:attempt+1,max_attempts:maxAttempts});
          retryAt=clock()+[2000,8000][attempt];continue;
        }
        return fail('transport','request_or_body_failed');
      } finally {
        clearTimeout(timer);init?.signal?.removeEventListener('abort',abort);
      }
      const sse=response.headers.get('content-type')?.includes('text/event-stream');
      let value=null;try{if(!sse)value=JSON.parse(text);}catch{}
      const events=sse?decodeSSE(text).events:[];
      const streamError=events.find(e=>e?.type==='error');
      let kind=classify(response.status,streamError??value);
      if(streamError&&kind==='other')kind='invalid_request';
      const usage=sse?usageFromSSE(text):value?.usage??null;
      const validation=sse?validateMessages(text):{complete:false,reason:'expected_messages_sse'};
      record({event:'response',lease,status:response.status,kind,code:safeCode(streamError??value),complete:validation.complete,validation_reason:validation.reason});
      // The complete response is buffered above, so none of its tools have
      // reached DSH. Recover once for this worker, with a fresh physical lease.
      // Retain all of the uncertain charge. Never execute partial JSON.
      if(url==='https://api.relaycore.cn/v1/messages' && response.status===200 &&
          sse && streamError && kind==='invalid_request' && validation.reason==='provider_error' &&
          totalUsage(usage)===null &&
          !relayRecoveryUsed && attempt+1<maxAttempts && !init?.signal?.aborted) {
        const code=streamError.error?.code??streamError.error?.type??streamError.code;
        const terminal=events.filter(event=>event?.type!=='ping');
        const known=['upstream_reasoning_only','upstream_stream_invalid_tool_arguments','upstream_stream_error'];
        if(known.includes(code) && !decodeSSE(text).malformed && terminal.at(-1)===streamError &&
            terminal.every(event=>event && typeof event.type==='string' && event.type!=='message_stop') &&
            !terminal.some(event=>event.type==='error' && event!==streamError)) {
          await retainUnknown(lease);
          relayRecoveryUsed=true;
          record({event:'relaycore_stream_recovery',code,lease,attempt:attempt+1,tools_delivered:0});
          retryAt=clock()+5000;
          continue;
        }
      }
      if(['quota','credentials','refusal','invalid_request'].includes(kind)) {
        hold(kind,'provider_'+kind,{status:response.status,code:safeCode(streamError??value)});
        await latch(kind);
        await settle(lease,usage);
        throw Object.assign(Error('Provider unavailable: '+kind),{code:'PROVIDER_UNAVAILABLE'});
      }
      await settle(lease,usage);
      if(totalUsage(usage)===null)return fail('accounting','usage_unavailable');
      if(kind==='temporary'||!validation.complete) {
        const rejectedTool=kind!=='temporary' && validation.reason==='invalid_tool_json' &&
          events.at(-1)?.type==='message_stop' ? invalidToolBlock(events) : null;
        const diagnostic=rejectedTool ? {block_index:rejectedTool.index,issue:rejectedTool.issue,
          json_offset:rejectedTool.position} : {};
        record({event:'rejected_response',lease,reason:kind==='temporary'?'temporary_http':validation.reason,...diagnostic});
        if(attempt+1>=maxAttempts)return fail(kind==='temporary'?'temporary_exhausted':'protocol',validation.reason??'temporary_http');
        if(rejectedTool) {
          const body=JSON.parse(init.body);
          if(!Array.isArray(body.messages))return fail('protocol','missing_messages');
          const name=body.tools?.find(t=>t.name===rejectedTool.name)?.name;
          const where=rejectedTool.position===null?'':' at JSON offset '+rejectedTool.position;
          const message='The previous response was rejected before any of its tools executed. Preserve earlier completed actions. '+
            'Tool block '+rejectedTool.index+(name?' ('+name+')':'')+' had '+rejectedTool.issue+where+'. ';
          const next=++jsonCorrections===1
            ? 'Return one complete tool input object. Encode quotes, backslashes and newlines inside string values as JSON.'
            : 'The correction also failed. Change how you express the action. Send one small independently valid tool call now, and put the remaining work in later turns.';
          body.messages=[...body.messages,{role:'user',content:message+next}];
          requestInit={...init,body:JSON.stringify(body)};
          record({event:'tool_json_correction',lease,attempt:attempt+1,correction:jsonCorrections,tools_executed:0,...diagnostic});
        }
        const raw=response.headers.get('retry-after'),seconds=raw===null?0:Number(raw);
        const delay=Number.isFinite(seconds)?seconds*1000:Date.parse(raw)-clock();
        if(delay>60000)return fail('temporary_exhausted','retry_after_exceeds_window');
        retryAt=clock()+Math.max(5000,Number.isFinite(delay)?delay:0);continue;
      }
      save({kind:'available'});
      const headers=new Headers(response.headers);headers.delete('content-length');headers.delete('content-encoding');
      return new Response(text,{status:response.status,statusText:response.statusText,headers});
    }
  };
}
if(process.env.PAIRED_AUDIT_DIR)globalThis.fetch=guardedFetch(globalThis.fetch,{directory:process.env.PAIRED_AUDIT_DIR});
