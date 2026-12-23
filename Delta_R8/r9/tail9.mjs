/** Replay one previously settled DSH turn. The caller binds it to a session,
 * request number and workspace. No network access or tool execution here. */
export function archived9(row) {
  function require9(ok, kind) {
    if (!ok) throw new Error('prefix_tail_' + kind);
  }
  const count = n => Number.isSafeInteger(n) && n >= 0;
  require9(row && ['solver', 'monitor'].includes(row.role) &&
    count(row.number) && row.model === 'gpt-6.2-sol' &&
    Array.isArray(row.blocks) && row.blocks.length > 0, 'row');
  const usage = row.usage;
  require9(count(usage?.input_tokens) && count(usage.output_tokens), 'usage');
  const total = usage.input_tokens + usage.output_tokens;
  require9(count(total) && total > 0 &&
    (usage.total_tokens === undefined || usage.total_tokens === total), 'total');
  const input = usage.input_tokens_details, output = usage.output_tokens_details;
  const cached = input?.cached_tokens ?? 0;
  const reasoning = output?.reasoning_tokens ?? 0;
  require9(count(cached) && cached <= usage.input_tokens &&
    count(reasoning) && reasoning <= usage.output_tokens, 'details');
  const suffix = 'archived_' + row.role + '_' + row.number;
  const receipt = {
    id: 'resp_' + suffix, object: 'response', created_at: 0, model: row.model,
    status: 'completed', output: [], usage: {...usage, total_tokens: total},
  };
  const frames = [], calls = new Set(), items = new Set();
  function emit(type, data) {
    frames.push('event: ' + type + '\ndata: ' + JSON.stringify({type, ...data}) + '\n\n');
  }
  emit('response.created', {response: {...receipt, status: 'in_progress', usage: null}});
  for (const [index, block] of row.blocks.entries()) {
    let item, start, event, delta;
    if (block?.type === 'tool-call') {
      require9(row.role === 'solver' &&
        ['read', 'grep', 'glob', 'kz_history', 'kz_update'].includes(block.name), 'tool');
      require9(typeof block.id === 'string' && /^[^|\s]+\|[^|\s]+$/u.test(block.id), 'id');
      const [call_id, id] = block.id.split('|');
      require9(!calls.has(call_id), 'duplicate_call');
      calls.add(call_id);
      require9(typeof block.arguments === 'string', 'arguments');
      let args;
      try { args = JSON.parse(block.arguments); }
      catch { throw new Error('prefix_tail_arguments'); }
      require9(args && typeof args === 'object' && !Array.isArray(args), 'arguments');
      item = {type: 'function_call', id, call_id, name: block.name, arguments: block.arguments};
      start = {...item, arguments: ''};
      event = 'response.function_call_arguments.delta';
      delta = block.arguments;
    } else {
      require9(['reasoning', 'text'].includes(block?.type) && typeof block.text === 'string', 'block');
      delta = block.text;
      if (block.type === 'reasoning') {
        item = {type: 'reasoning', id: 'rs_' + suffix + '_' + index,
          summary: [{type: 'summary_text', text: delta}]};
        start = {...item, summary: []};
        event = 'response.reasoning_summary_text.delta';
      } else {
        item = {type: 'message', id: 'msg_' + suffix + '_' + index, role: 'assistant',
          content: [{type: 'output_text', text: delta, annotations: []}]};
        start = {...item, content: []};
        event = 'response.output_text.delta';
      }
    }
    require9(!items.has(item.id), 'duplicate_item');
    items.add(item.id);
    receipt.output.push(item);
    emit('response.output_item.added', {output_index: index, item: start});
    emit(event, {output_index: index, item_id: item.id, content_index: 0, summary_index: 0, delta});
    emit('response.output_item.done', {output_index: index, item});
  }
  emit('response.completed', {response: receipt});
  return new Response(frames.join(''), {headers: {'content-type': 'text/event-stream'}});
}
