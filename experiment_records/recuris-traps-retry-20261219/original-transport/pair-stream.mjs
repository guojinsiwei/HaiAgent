// From the v8p cddabee04863 guard. The caller releases a stream only after settlement.
export const endpoint = 'https://api-cn.relaycore.cn/v1/responses';
export const model = 'gpt-6.2-sol';
export const gptIdleMs = 360000;
export const label = value => typeof value === 'string' && value.trim() ? value.trim().slice(0,256) : null;
const lifecycle = new Set(['response.created','response.in_progress','response.completed','response.incomplete','response.failed']);
// Ignore only JSON layout, never string contents, key order or number spelling.
function sameArguments(left,right) {
  if(left===right)return true;
  if(typeof left!=='string'||typeof right!=='string')return false;
  try {JSON.parse(left);JSON.parse(right);}catch{return false;}
  const compact=s=>s.replace(/"(?:\\.|[^"\\])*"|[ \t\r\n]+/g,m=>m[0]==='"'?m:'');
  return compact(left)===compact(right);
}

// pi-ai pairs events by output_index, while the Responses wire also uses item_id.
// Validate both bindings before giving the SDK any part of a tool call.
function toolReceipts() {
  const started=new Map(), done=new Map(), parts=new Map(), ended=new Set(), slots=new Map();
  const issues=new Set(), otherIds=new Set();
  let alignment;
  const flag=code=>issues.add(code);
  function accept(e) {
    const item=e.item;
    if (item?.type==='custom_tool_call'||e.type.startsWith('response.custom_tool_call_input.'))
      flag('unsupported_tool');
    const field=e.type.startsWith('response.function_call_arguments.');
    const call=item?.type==='function_call';
    if (!field && !['response.output_item.added','response.output_item.done'].includes(e.type)) return;
    const id=field?e.item_id:item?.id;
    if (e.output_index!==undefined) {
      const i=e.output_index;
      if (!Number.isSafeInteger(i)||i<0) flag('invalid_index');
      const slot=slots.get(i);
      if (slot&&(slot.call||call||field)&&(slot.id!==id||slot.call!==!!(field||call))) flag('index_conflict');
      slots.set(i,{id,call:field||call});
    }
    if(!field&&!call){if(id)otherIds.add(id);return;}
    if(!label(id))flag('missing_item_id');
    if(done.has(id))flag('event_after_done');
    if(field) {
      if(ended.has(id))flag('event_after_arguments');
      if(e.type==='response.function_call_arguments.delta') {
        if(typeof e.delta!=='string')flag('invalid_delta');
        else parts.set(id,(parts.get(id)??'')+e.delta);
      } else if(e.type==='response.function_call_arguments.done') {
        if(parts.has(id)&&!sameArguments(parts.get(id),e.arguments))flag('delta_done_mismatch');
        parts.set(id,e.arguments);
        ended.add(id);
      } else flag('unknown_argument_event');
    } else if(e.type==='response.output_item.added') {
      if(started.has(id))flag('duplicate_start');
      started.set(id,item);
    } else done.set(id,item);
  }
  function check(output) {
    const ids=new Set(),calls=new Set();
    // A relay may compact or expand the list of reasoning/message items in
    // completed.output. A single unambiguous streamed call has no ordering
    // ambiguity. Preserve its SDK slot and verify every identity and payload
    // below. Never reindex parallel calls or release a provisional tool.
    const indexed=[...slots].filter(([,s])=>s.call);
    for(const [i,slot] of indexed) {
      if(output[i]?.id===slot.id&&output[i]?.type==='function_call')continue;
      const j=output.findIndex(x=>x?.id===slot.id&&x.type==='function_call');
      const unique=j>=0 && indexed.length===1 && started.size===1 && done.size===1 &&
        started.has(slot.id) && done.has(slot.id) && !otherIds.has(slot.id) &&
        output.every((x,k)=>k===j || (['message','reasoning'].includes(x?.type)&&x.id!==slot.id));
      if(!unique)flag('terminal_index_mismatch');
      else alignment={kind:'unique_function',stream_index:i,terminal_index:j};
    }
    for(const item of output) {
      if(item?.type==='custom_tool_call')flag('unsupported_tool');
      if(item?.type!=='function_call')continue;
      if(![item.name,item.id,item.call_id].every(label))flag('missing_identity');
      if(calls.has(item.call_id)||ids.has(item.id))flag('duplicate_identity');
      calls.add(item.call_id);
      ids.add(item.id);
      let args;
      try {if(typeof item.arguments==='string')args=JSON.parse(item.arguments);}catch {}
      if(!args||typeof args!=='object'||Array.isArray(args))flag('invalid_json_object');
      for(const source of [started.get(item.id),done.get(item.id)]) {
        if(source&&(source.name!==item.name||source.call_id!==item.call_id||
           source.namespace!==item.namespace))flag('identity_mismatch');
      }
      if(!done.has(item.id))flag('missing_done');
      else if(!sameArguments(done.get(item.id).arguments,item.arguments))flag('done_final_mismatch');
      if(parts.has(item.id)&&!sameArguments(parts.get(item.id),item.arguments))flag('delta_final_mismatch');
    }
    for(const id of [...started.keys(),...parts.keys(),...done.keys()])
      if(!ids.has(id))flag('unmatched_item');
    return issues.size?{issues:[...issues],started:started.size,done:done.size,terminal:ids.size}:null;
  }
  return {accept,check,get alignment(){return alignment;}};
}
export function usageForLedger(usage) {
  const input = usage?.input_tokens;
  const output = usage?.output_tokens;
  const cached = usage?.input_tokens_details?.cached_tokens ?? 0;
  const written = usage?.input_tokens_details?.cache_write_tokens ?? 0;
  if (![input,output,cached,written,usage?.total_tokens].every(n=>Number.isSafeInteger(n)&&n>=0) ||
      cached+written>input || usage.total_tokens!==input+output) throw Error('invalid_gpt_usage');
  return {input_tokens:input-cached-written,output_tokens:output,cache_read_input_tokens:cached,cache_creation_input_tokens:written};
}

export async function completedStream(response, onBytes=()=>{}) {
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) throw Error('expected_responses_sse');
  const reader=response.body.getReader();
  const decoder=new TextDecoder('utf-8',{fatal:true});
  const frames=[],tools=toolReceipts(),observed={};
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
        // Deliver exactly one slot per validated tool. pi-ai creates it on
        // output_item.done, so provisional names/deltas never reach a tool.
        if(!event.type.startsWith('response.function_call_arguments.') &&
           !(event.type==='response.output_item.added'&&event.item?.type==='function_call'))
          frames.push('event: '+event.type+'\ndata: '+JSON.stringify(event)+'\n\n');
        if(event.type==='error') {
          const e=Error('gpt_responses_error_event');
          e.providerError=event.error??event;
          e.receipt={event:event.type,usage_state:'missing'};
          throw e;
        }
        if(event.type.startsWith('response.output') || event.type.startsWith('response.function_call')) outputStarted=true;
        tools.accept(event);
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
          const retry=complete&&!outputStarted&&
            Array.isArray(final.output)&&final.output.length===0;
          return {usage,final,identity:observed,terminalEvent:event.type,damage,
            reject:retry?'gpt_invalid_sse_json':'gpt_corrupt_stream_metered'};
        }
        if(failed) {
          const transient=['server_error','upstream_timeout','timeout','request_timeout','service_unavailable',
            'overloaded','internal_server_error'].includes(final.error?.code);
          const retry=transient&&event.type==='response.failed'&&final.status==='failed'&&
            final.model===model&&observed.model===model&&!conflictingIds&&!outputStarted&&
            Array.isArray(final.output)&&!final.output.length;
          return {usage,final,identity:observed,conflictingIds,terminalEvent:event.type,
            reject:retry?'gpt_failed_transient_metered':'gpt_response_failed'};
        }
        let reject=complete?null:'incomplete_gpt_response';
        if(!Array.isArray(final.output)) reject='invalid_gpt_output';
        const toolIssue=tools.check(Array.isArray(final.output)?final.output:[]);
        if(!reject&&toolIssue)reject='invalid_gpt_tool_arguments';
        if(!reject&&conflictingIds)reject='gpt_response_id_changed';
        if(observed.model!==model)reject='unexpected_gpt_model_identity';
        return {body:reject?null:frames.join(''),usage,final,identity:observed,conflictingIds,toolIssue,reject,
          alignment:reject?undefined:tools.alignment};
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

export function idleWatchdog(parent, idleMs) {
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

