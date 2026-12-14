// Preserve DSH's Messages interface while using the stable group's Chat endpoint.
const origin = 'https://api-cn.relaycore.cn';
export const messagesEndpoint = `${origin}/v1/messages`;
export const chatEndpoint = `${origin}/v1/chat/completions`;
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);

function text(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content) || content.some(block => block.type !== 'text' || typeof block.text !== 'string')) {
    throw Error('stable_chat_unsupported_text_content');
  }
  return content.map(block => block.text).join('');
}

export function chatRequest(body) {
  if (body.model !== 'deepseek-flash' || body.stream !== true || body.thinking?.type !== 'disabled' || !Array.isArray(body.messages)) {
    throw Error('stable_chat_unexpected_request');
  }
  const {system, messages: history, tools, stop_sequences, tool_choice, ...params} = body;
  const messages = system ? [{role:'system', content:text(system)}] : [];
  for (const {role, content} of history) {
    const blocks = typeof content === 'string' ? [{type:'text',text:content}] : content;
    if (role === 'assistant') {
      const calls = [];
      const parts = [];
      for (const block of blocks) {
        if (block.type === 'tool_use' && record(block.input) && block.id && block.name) {
          calls.push({id:block.id,type:'function',function:{name:block.name, arguments:JSON.stringify(block.input)}});
        } else if (block.type === 'text') parts.push(block);
        else throw Error('stable_chat_unsupported_assistant_content');
      }
      const content = text(parts);
      messages.push(calls.length ? {role, content:content || null, tool_calls:calls} : {role, content});
    } else if (role === 'user') {
      const parts = [];
      for (const block of blocks) {
        if (block.type === 'tool_result' && block.tool_use_id) {
          if (parts.length) messages.push({role,content:text(parts.splice(0))});
          messages.push({role:'tool',tool_call_id:block.tool_use_id, content:text(block.content ?? '')});
        } else parts.push(block);
      }
      if (parts.length) messages.push({role,content:text(parts)});
    } else if (role === 'system') messages.push({role,content:text(blocks)});
    else throw Error('stable_chat_unexpected_role');
  }
  const request = {...params, messages, stream_options:{include_usage:true}};
  if (tools?.length) request.tools = tools.map(({name, description, input_schema, defer_loading}) => {
    if (defer_loading) throw Error('stable_chat_unsupported_deferred_tool');
    return {type:'function',function:{name,description,parameters:input_schema}};
  });
  if (stop_sequences) request.stop = stop_sequences;
  if (tool_choice) {
    const choices = {auto:'auto', any:'required', none:'none'};
    request.tool_choice = tool_choice.type === 'tool'
      ? {type:'function',function:{name:tool_choice.name}} : choices[tool_choice.type];
    if (!request.tool_choice) throw Error('stable_chat_unsupported_tool_choice');
  }
  return request;
}

function normalizedUsage(usage) {
  const input = usage?.prompt_tokens;
  const output = usage?.completion_tokens;
  const cached = usage?.prompt_tokens_details?.cached_tokens ?? usage?.prompt_cache_hit_tokens;
  if (![input, output, cached].every(n => Number.isSafeInteger(n) && n >= 0)
      || cached > input || usage.total_tokens !== input + output) return null;
  return {input_tokens:input-cached,output_tokens:output,cache_read_input_tokens:cached,cache_creation_input_tokens:0};
}

const stopReasons = {stop:'end_turn',length:'max_tokens',tool_calls:'tool_use'};
const sse = (type, payload = {}) => `event: ${type}\ndata: ${JSON.stringify({type,...payload})}\n\n`;

export function messagesStream(response) {
  const encoder = new TextEncoder(), decoder = new TextDecoder('utf-8',{fatal:true});
  const calls = new Map(), identity = {}, content = [];
  let buffer = '', finish, usage, done = false, bytes = 0;
  function emitFinal(controller) {
    if (!stopReasons[finish] || !identity.id || !identity.model) throw Error('stable_chat_missing_completion');
    const bill = normalizedUsage(usage);
    const frames = [sse('message_start',{message:{...identity,type:'message',role:'assistant',content:[],
      stop_reason:null,stop_sequence:null,usage:bill ? {...bill,output_tokens:0} : {}}})];
    const blocks = [];
    if (content.length) blocks.push([{type:'text',text:''},{type:'text_delta',text:content.join('')}]);
    for (const c of [...calls.entries()].sort(([a],[b]) => a-b).map(([,call]) => call)) {
      if (!c.id || !c.name || !c.arguments) throw Error('stable_chat_missing_tool_identity');
      blocks.push([{type:'tool_use',id:c.id,name:c.name,input:{}},{type:'input_json_delta',partial_json:c.arguments}]);
    }
    for (const [index,[block,delta]] of blocks.entries()) {
      frames.push(sse('content_block_start',{index,content_block:block}),sse('content_block_delta',{index,delta}),sse('content_block_stop',{index}));
    }
    frames.push(sse('message_delta',{delta:{stop_reason:stopReasons[finish],stop_sequence:null},usage:bill ?? {}}),sse('message_stop'));
    controller.enqueue(encoder.encode(frames.join('')));
  }
  function consume(frame, controller) {
    const data = frame.split(/\r?\n/).filter(l=>l.startsWith('data:')).map(l=>l.slice(5).trimStart()).join('\n');
    if (!data) return;
    if (data === '[DONE]') {
      emitFinal(controller);
      done = true;
      return;
    }
    const chunk = JSON.parse(data);
    if (chunk.error) {
      controller.enqueue(encoder.encode(sse('error',{error:chunk.error})));
      done = true;
      return;
    }
    for (const field of ['id','model','model_version','model_snapshot','system_fingerprint']) {
      if (typeof chunk[field] === 'string' && chunk[field]) identity[field] = chunk[field];
    }
    if (chunk.usage) usage = chunk.usage;
    for (const choice of chunk.choices ?? []) {
      if (choice.index !== 0) throw Error('stable_chat_multiple_choices');
      if (choice.finish_reason) finish = choice.finish_reason;
      const delta = choice.delta ?? {};
      if (delta.content) content.push(delta.content);
      for (const c of delta.tool_calls ?? []) {
        if (!Number.isSafeInteger(c.index) || c.index < 0) throw Error('stable_chat_invalid_tool_index');
        if (!calls.has(c.index)) calls.set(c.index,{id:'',name:'',arguments:''});
        const target = calls.get(c.index);
        if (c.id && target.id && c.id !== target.id) throw Error('stable_chat_tool_id_changed');
        target.id ||= c.id ?? '';
        target.name += c.function?.name ?? '';
        target.arguments += c.function?.arguments ?? '';
      }
    }
  }
  function feed(controller) {
    let boundary;
    while (!done && (boundary = /\r?\n\r?\n/.exec(buffer))) {
      const frame = buffer.slice(0,boundary.index);
      buffer = buffer.slice(boundary.index + boundary[0].length);
      consume(frame,controller);
    }
    if (done) controller.terminate();
  }
  const transform = new TransformStream({
    transform(chunk, controller) {
      bytes += chunk.byteLength;
      if (bytes > 16*1024*1024) throw Error('stable_chat_response_size_limit');
      buffer += decoder.decode(chunk,{stream:true});
      feed(controller);
      // Feed the original guard's idle watchdog while assembling the response.
      if (!done) controller.enqueue(encoder.encode(sse('ping')));
    },
    flush(controller) {
      buffer += decoder.decode();
      feed(controller);
      if (!done) throw Error('stable_chat_stream_missing_done');
    }
  });
  return response.body.pipeThrough(transform);
}

export function stableChatFetch(fetch) {
  return async (input, init) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    if (url !== messagesEndpoint) throw Error('stable_chat_disallowed_endpoint');
    const headers = new Headers(init.headers);
    if (!headers.get('authorization') && headers.get('x-api-key')) headers.set('authorization', `Bearer ${headers.get('x-api-key')}`);
    for (const name of ['x-api-key','anthropic-version','anthropic-beta','content-length']) headers.delete(name);
    const upstream = await fetch(chatEndpoint,{...init,headers,body:JSON.stringify(chatRequest(JSON.parse(init.body))),redirect:'error'});
    if (!upstream.ok || !upstream.headers.get('content-type')?.includes('text/event-stream')) return upstream;
    const out = new Headers(upstream.headers);
    out.delete('content-length'); out.delete('content-encoding');
    return new Response(messagesStream(upstream),{status:upstream.status,headers:out});
  };
}
