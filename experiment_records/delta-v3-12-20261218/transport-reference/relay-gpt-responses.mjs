import fs from 'node:fs';
import {AsyncLocalStorage} from 'node:async_hooks';
import {SpendingClient, totalUsage} from './spending-client.mjs';

export const gptRequestScope = new AsyncLocalStorage();
export const endpoint = 'https://api-cn.relaycore.cn/v1/responses';
export const model = 'gpt-6.2-sol';
const gptIdleMs = 360000;
const label = value => typeof value === 'string' && value.trim() ? value.trim().slice(0,256) : null;
const lifecycle = new Set(['response.created','response.in_progress','response.completed','response.incomplete','response.failed']);
const retryable = new Set([
  'gpt_stream_idle_timeout','gpt_stream_missing_final_receipt','gpt_stream_transport_error',
  'gpt_invalid_sse_json','gpt_response_id_changed','invalid_gpt_tool_arguments',
  'duplicate_gpt_tool_item','unmatched_gpt_tool_receipt','gpt_failed_transient_metered',
]);

export function usageForLedger(usage) {
  const input = usage?.input_tokens;
  const output = usage?.output_tokens;
  const cached = usage?.input_tokens_details?.cached_tokens ?? 0;
  const written = usage?.input_tokens_details?.cache_write_tokens ?? 0;
  if (![input,output,cached,written].every(n=>Number.isSafeInteger(n)&&n>=0) ||
      cached+written>input || usage.total_tokens!==input+output) throw Error('invalid_gpt_usage');
  return {input_tokens:input-cached-written,output_tokens:output,cache_read_input_tokens:cached,cache_creation_input_tokens:written};
}

export async function completedStream(response, onBytes=()=>{}) {
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) throw Error('expected_responses_sse');
  const reader=response.body.getReader();
  const decoder=new TextDecoder('utf-8',{fatal:true});
  const frames=[],doneItems=new Map(),observed={};
  let buffer='',size=0,responseId,conflictingIds,outputStarted=false,lastCR=false,scan=0,damage;
  try {
    while (true) {
      let step;
      try {step=await reader.read();}
      catch (cause) {throw Error('gpt_stream_transport_error',{cause});}
      const {done,value}=step;
      if (value?.byteLength) onBytes();
      size+=value?.byteLength??0;
      if(size>16*1024*1024) throw Error('gpt_response_size_limit');
      // Dispatch CR immediately, even when the server keeps the socket
      // open. Suppress only the LF belonging to a cross-chunk CRLF.
      let decoded;
      try {decoded=done?decoder.decode():decoder.decode(value,{stream:true});}
      catch {throw Error('gpt_invalid_sse_utf8');}
      if(decoded.length) {
        if(lastCR&&decoded.startsWith('\n')) decoded=decoded.slice(1);
        lastCR=decoded.endsWith('\r');
      }
      buffer+=decoded.replace(/\r\n?/g,'\n')+(done?'\n\n':'');
      let boundary;
      while ((boundary=buffer.indexOf('\n\n',scan))>=0) {
        const frame=buffer.slice(0,boundary);
        buffer=buffer.slice(boundary+2);
        scan=0;
        const fields=frame.split('\n').filter(line=>line==='data'||line.startsWith('data:'));
        const data=fields.map(line=>line.slice(5).replace(/^ /,'')).join('\n');
        // Empty named frames and comments carry no JSON event.
        if(!data.trim() || data.trim()==='[DONE]') continue;
        let event;
        try {event=JSON.parse(data);}
        catch (cause) {
          if(damage) throw Error('gpt_invalid_sse_json');
          const offset=/\bposition (\d+)/.exec(cause.message)?.[1];
          damage={events_before:frames.length,wire_bytes_seen:size,data_bytes:Buffer.byteLength(data),
            data_lines:fields.length,at_eof:done,offset:offset?Number(offset):null,
            shape:/^\s*\{/.test(data)?'object':/^\s*</.test(data)?'markup':'other',
            output_started:outputStarted};
          // Quarantine the entire response. Only a matching terminal receipt
          // from this already identified stream may settle its cost.
          if(!responseId||conflictingIds||observed.model!==model) throw Error('gpt_invalid_sse_json');
          continue;
        }
        if(typeof event?.type!=='string' || !/^[a-z0-9_.-]+$/i.test(event.type)) throw Error('gpt_invalid_sse_event_type');
        frames.push('event: '+event.type+'\ndata: '+JSON.stringify(event)+'\n\n');
        if(event.type==='error') {
          const e=Error('gpt_responses_error_event');
          e.providerError=event.error??event;
          e.receipt={event:event.type,usage_state:'missing'};
          throw e;
        }
        if(event.type.startsWith('response.output') || event.type.startsWith('response.function_call')) outputStarted=true;
        if(event.type==='response.output_item.done' && event.item?.type==='function_call') {
          if(doneItems.has(event.item.id)) throw Error('duplicate_gpt_tool_item');
          doneItems.set(event.item.id,event.item);
        }
        if(!lifecycle.has(event.type)) continue;
        const terminal=!['response.created','response.in_progress'].includes(event.type);
        const final=event.response;
        if(typeof final?.id!=='string' || !final.id) {
          if(terminal) throw Error('gpt_final_response_id_missing');
          continue;
        }
        if(responseId && responseId!==final.id) conflictingIds??=[label(responseId),label(final.id)];
        responseId??=final.id;
        const currentModel=label(final.model);
        if(currentModel && (observed.model===undefined || currentModel!==model)) observed.model=currentModel;
        for(const [field,value] of [
          ['model_version',final.model_version??final.modelVersion],
          ['model_snapshot',final.model_snapshot??final.modelSnapshot],
          ['system_fingerprint',final.system_fingerprint],
        ]) {
          const detail=label(value);
          if(detail) observed[field]=detail;
        }
        if(!terminal) continue;
        const failed=event.type==='response.failed'||final.status==='failed'||final.error!=null;
        const complete=event.type==='response.completed'&&final.status==='completed'&&!failed;
        let usage;
        try {usage=usageForLedger(final.usage);}
        catch(error) {
          const state=final.usage==null?'missing':'invalid';
          if(failed) error.message='gpt_failed_'+state+'_usage';
          else if(!complete) error.message='gpt_incomplete_'+state+'_usage';
          error.providerError=final.error;
          error.receipt={response_id:label(final.id),event:event.type,usage_state:state,
            fields:Object.keys(final).sort(),usage_fields:Object.keys(final.usage??{}).sort()};
          throw error;
        }
        if(damage) {
          if(conflictingIds||responseId!==final.id||final.model!==model||observed.model!==model)
            throw Error('gpt_invalid_sse_json');
          const retry=complete&&!outputStarted&&doneItems.size===0&&
            Array.isArray(final.output)&&final.output.length===0;
          return {usage,final,identity:observed,terminalEvent:event.type,damage,
            reject:retry?'gpt_invalid_sse_json':'gpt_corrupt_stream_metered'};
        }
        if(failed) {
          const transient=['server_error','upstream_timeout','timeout','request_timeout','service_unavailable',
            'overloaded','internal_server_error'].includes(final.error?.code);
          const retry=transient&&event.type==='response.failed'&&final.status==='failed'&&
            final.model===model&&observed.model===model&&!conflictingIds&&!outputStarted&&
            doneItems.size===0&&Array.isArray(final.output)&&!final.output.length;
          return {usage,final,identity:observed,conflictingIds,terminalEvent:event.type,
            reject:retry?'gpt_failed_transient_metered':'gpt_response_failed'};
        }
        let reject=complete?null:'incomplete_gpt_response';
        const calls=final.output?.filter(item=>item.type==='function_call')??[];
        const callIds=new Set();
        for(const item of calls) {
          const delivered=doneItems.get(item.id);
          let args;
          try {args=JSON.parse(item.arguments);}catch {}
          if(!args||typeof args!=='object'||Array.isArray(args)||!item.name||!item.call_id||callIds.has(item.call_id)||
             delivered?.arguments!==item.arguments||delivered?.name!==item.name||delivered?.call_id!==item.call_id) reject='invalid_gpt_tool_arguments';
          callIds.add(item.call_id);
        }
        if(calls.length!==doneItems.size) reject='unmatched_gpt_tool_receipt';
        if(conflictingIds) reject='gpt_response_id_changed';
        if(observed.model && observed.model!==model) reject='unexpected_gpt_model_identity';
        return {body:frames.join(''),usage,final,identity:observed,conflictingIds,reject};
      }
      scan=Math.max(0,buffer.length-1);
      if(done) throw Error('gpt_stream_missing_final_receipt');
    }
  } catch(error) {
    if(damage) {
      error.receipt={...error.receipt,sse_damage:damage};
      error.message='gpt_invalid_sse_json';
    }
    error.identity=observed;
    error.conflictingIds=conflictingIds;
    throw error;
  } finally {
    void reader.cancel().catch(()=>{});
  }
}

function idleWatchdog(parent, idleMs) {
  const controller=new AbortController();
  const signal=parent?AbortSignal.any([parent,controller.signal]):controller.signal;
  let timer;
  const pulse=()=>{
    clearTimeout(timer);
    timer=setTimeout(()=>controller.abort(Error('gpt_stream_idle_timeout')),idleMs);
  };
  pulse();
  return {signal,pulse,close:()=>clearTimeout(timer),expired:()=>controller.signal.aborted};
}

export function guardedResponses(nativeFetch,{directory,key,budget=new SpendingClient(),idleMs=gptIdleMs}) {
  let blocked=false;
  const record=(name,event)=>fs.appendFileSync(directory+'/'+name+'.jsonl',JSON.stringify({time:Date.now(),...event})+'\n');
  const event=(name,detail)=>record('provider-events',{time:Date.now()/1000,event:name,...detail});
  const safeError=message=>label(message)?.replaceAll(key,'[redacted]').replace(/\bsk-[A-Za-z0-9_-]{8,}/g,'[redacted]');
  const describeFailure=(info,receipt,headerMs)=>{
    const text=value=>typeof value==='string'?label(value
      .replaceAll(key,'[redacted]')
      .replace(/\b(?:sk-|rk-)[\w-]+/gi,'[redacted]')
      .replace(/\bBearer\s+[^\s"']+/gi,'Bearer [redacted]')
      .replace(/((?:api[-_]?key|password|token|secret|authorization)\s*[:=]\s*)[^\s"']+/gi,'$1[redacted]')
      .replace(/[\r\n\t]+/g,' ')):null;
    return {terminal_event:receipt?.event??null,usage_state:receipt?.usage_state??'missing',
      ...(receipt?.sse_damage && {sse_damage:receipt.sse_damage}),
      error_code:text(info?.code),error_type:text(info?.type),
      error_message:text(info?.message??(typeof info==='string'?info:null)),
      elapsed_after_headers_ms:headerMs==null?null:Date.now()-headerMs};
  };
  const identity=(lease,status,response,head)=>{
    const modelVersion=label(response?.model_version)??label(head?.get('x-model-version'));
    const snapshot=label(response?.model_snapshot)??label(head?.get('x-model-snapshot'));
    const returnedModel=label(response?.model);
    event('llm_identity',{lease,status,returned_model:returnedModel,returned_model_status:returnedModel?'disclosed':'not_disclosed',
      model_version:modelVersion,model_snapshot:snapshot,model_version_status:modelVersion||snapshot?'disclosed':'not_disclosed',
      system_fingerprint:label(response?.system_fingerprint)??label(head?.get('x-system-fingerprint'))});
  };
  const stop=(name,reason)=>{
    blocked=true;
    const proof=JSON.stringify({reason,kind:'protocol'});
    fs.writeFileSync(directory+'/'+name+'.json',proof);
    if(name==='provider-stop') fs.writeFileSync(directory+'/provider-state.json',proof);
  };
  return async(input,init)=>{
    if(blocked) throw Error('gpt_request_admission_closed');
    const url=typeof input==='string'?input:input instanceof URL?input.href:input.url;
    const headers=new Headers(init?.headers);
    if(url!==endpoint||!key||headers.get('authorization')!=='Bearer '+key) throw Error('gpt_route_credentials_mismatch');
    const request=JSON.parse(init.body);
    if(request.model!==model||request.stream!==true||!Number.isSafeInteger(request.max_output_tokens)) throw Error('invalid_gpt_request_shape');
    request.store=false;
    request.reasoning={...request.reasoning,effort:'low'};
    delete request.temperature;
    headers.delete('content-length');
    const context=gptRequestScope.getStore()??{};
    if (process.env.DELTA_MONITOR_ARM==='monitor-off' && context.role==='monitor') {
      stop('provider-stop','monitor_ablation_contract_violation');
      throw Error('Disabled Monitor attempted a model request');
    }
    const retryAllowed=(attempt,reason)=>attempt===0&&!blocked&&!init.signal?.aborted&&retryable.has(reason);
    for (let attempt=0; ; attempt++) {
      let lease;
      try {lease=await budget.reserve(endpoint,{...init,body:JSON.stringify({model,max_tokens:request.max_output_tokens})});}
      catch(error) {stop('budget-stop',error.message);throw error;}
      event('request',{lease,attempt,requested_model:model,endpoint,role:context.role??null,logical_request:context.number??null});
      record('route',{event:'request',model,lease,attempt});
      record('route',{event:'request_shape',model,lease,stream:true,max_tokens:request.max_output_tokens,thinking:'low',tool_count:request.tools?.length??0});
      const watch=idleWatchdog(init.signal,idleMs);
      let upstream,result,error,headerMs;
      try {
        upstream=await nativeFetch(input,{...init,headers,signal:watch.signal,body:JSON.stringify(request),redirect:'error'});
        watch.pulse();
        headerMs=Date.now();
        record('route',{event:'response',status:upstream.status,lease});
        const requestId=label(upstream.headers.get('x-request-id')??upstream.headers.get('request-id'));
        event('response_headers',{lease,status:upstream.status,ids:{'x-request-id':requestId}});
        if(!upstream.ok) {
          const provider=await upstream.json().catch(()=>null);
          event('response',{lease,status:upstream.status,code:label(provider?.error?.code??provider?.error?.type),
            error_message:safeError(provider?.error?.message),complete:false});
          throw Error('gpt_http_'+upstream.status);
        }
        result=await completedStream(upstream,watch.pulse);
      } catch(e) {error=e;}
      finally {watch.close();}
      if(error) {
        const reason=init.signal?.aborted?'gpt_caller_cancelled':watch.expired()?'gpt_stream_idle_timeout':
          !upstream&&['TypeError','AbortError'].includes(error.name)?'gpt_stream_transport_error':error.message;
        const diagnostic=describeFailure(error.providerError,error.receipt,headerMs);
        record('gpt-settlement',{lease,status:'unknown',reason,identity:error.identity,receipt:error.receipt,
          conflicting_ids:error.conflictingIds,...diagnostic});
        if(!upstream) event('transport_error',{lease,error_code:reason,error_type:error.name});
        else if(upstream.ok) event('response',{lease,status:upstream.status,code:reason,complete:false,...diagnostic});
        identity(lease,upstream?.status??null,error.identity,upstream?.headers);
        event('settlement_attempt',{lease,tokens:null,usage_known:false});
        try {await budget.settle(lease,null);}
        catch(settlementError) {
          if(settlementError.message!=='usage_unavailable') {
            stop('budget-stop',settlementError.message);
            throw settlementError;
          }
        }
        // An unknown settlement is incompatible with a complete paired trial.
        event('reconciliation_required',{lease,reason,output_delivered:false});
        stop('provider-stop',reason);
        throw Error(reason,{cause:error});
      }
      const diagnostic=result.terminalEvent?describeFailure(result.final.error,
        {event:result.terminalEvent,usage_state:'reported',sse_damage:result.damage},headerMs):{};
      record('gpt-settlement',{lease,response_id:result.final.id,model:result.identity.model??null,usage:result.usage,...diagnostic,
        provider_usage:result.final.usage,status:result.final.status,rejected:result.reject,conflicting_ids:result.conflictingIds});
      event('response',{lease,status:upstream.status,code:result.reject,complete:!result.reject,...diagnostic});
      identity(lease,upstream.status,result.identity,upstream.headers);
      const tokens=totalUsage(result.usage);
      event('settlement_attempt',{lease,tokens,usage_known:true});
      try {await budget.settle(lease,result.usage);}
      catch(error) {stop('budget-stop',error.message);throw error;}
      event('settlement_accepted',{lease,tokens,usage:result.usage});
      if(result.reject) {
        if(retryAllowed(attempt,result.reject)) {
          event('stream_retry',{lease,reason:result.reject,next_attempt:attempt+1,output_delivered:false});
          continue;
        }
        stop('provider-stop',result.reject);
        throw Error(result.reject);
      }
      const responseHeaders=new Headers(upstream.headers);
      responseHeaders.delete('content-length');
      responseHeaders.delete('content-encoding');
      return new Response(result.body,{headers:responseHeaders,status:upstream.status});
    }
  };
}

if(process.env.PAIRED_AUDIT_DIR&&process.env.RELAYCORE_API_KEY) {
  globalThis.fetch=guardedResponses(globalThis.fetch,{directory:process.env.PAIRED_AUDIT_DIR,key:process.env.RELAYCORE_API_KEY});
}
