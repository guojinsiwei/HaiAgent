"""R11 private G2 overlay. Only a single, closed, empty assistant envelope may vanish."""


def adapt(tmp):
    from stream81 import replace_once
    stream = tmp/'infra/pair-stream.mjs'
    guard = tmp/'infra/pair-responses.mjs'
    replace_once(stream, 'function g2Binding(window) {', """function g2Binding(window) {
  const itemEvents=[], hasDelta=new Set();
  let extraSummary, intermediateOutput=false;
  const emptyAssistant=(x,status)=>x?.type==='message' && x.role==='assistant' &&
    (x.status===undefined || x.status===status) &&
    Object.keys(x).every(k=>['type','id','role','status','content'].includes(k)) &&
    Array.isArray(x.content) && x.content.length===0;
  function emptyEnvelope(id) {
    if(intermediateOutput || !emptyAssistant(starts.get(id),'in_progress') ||
       !emptyAssistant(ends.get(id),'completed') || hasDelta.has(id))return false;
    const pair=itemEvents.filter(e=>e.id===id);
    if(pair.length!==2 || pair[0].kind!=='response.output_item.added' ||
       pair[1].kind!=='response.output_item.done')return false;
    const n=pair[0].index;
    return Number.isSafeInteger(n) && n>=0 && pair[1].index===n &&
      itemEvents.every(e=>e.valid && (e.id===id || e.index!==n));
  }""")
    replace_once(stream, 'const r=e.response;\n      if (!r?.id)',
                 """const r=e.response;
      if(['response.created','response.in_progress'].includes(e.type) &&
         r?.output!=null && (!Array.isArray(r.output)||r.output.length))intermediateOutput=true;
      if (!r?.id)""")
    replace_once(stream, 'const item=e.item, id=item?.id??e.item_id;',
                 """const item=e.item, id=item?.id??e.item_id;
    const envelope=['response.output_item.added','response.output_item.done'].includes(e.type);
    itemEvents.push({id,kind:e.type,index:e.output_index,valid:!!label(id) &&
      (!item || e.item_id===undefined || item.id===e.item_id) &&
      (!envelope || Object.keys(e).every(k=>['type','sequence_number','response_id','output_index','item_id','item'].includes(k)))});
    if(e.type.endsWith('.delta') || Object.hasOwn(e,'delta'))hasDelta.add(id);""")
    replace_once(stream, '    for(const [id,x] of [...starts,...ends]) {',
                 """    const extras=[...new Map([...starts,...ends])].filter(([id,x])=>
      x.type!=='reasoning' && byId.get(id)?.type!==x.type);
    if(extras.length)extraSummary={
      count:extras.length,
      messages:extras.filter(([,x])=>x.type==='message').length,
      calls:extras.filter(([,x])=>x.type==='function_call').length,
      has_delta:extras.some(([id])=>hasDelta.has(id))
    };
    for(const [id,x] of [...starts,...ends]) {
      if(extras.length===1 && !byId.has(id) && emptyEnvelope(id))continue;""")
    replace_once(stream, 'return {observe,confirm,get rejection(){return bad;}};',
                 'return {observe,confirm,get rejection(){return bad;},get extra(){return extraSummary;}};')
    replace_once(stream, 'bindingFailure:conflictingIds&&!binding?alias.rejection:undefined,',
                 'bindingFailure:conflictingIds&&!binding?alias.rejection:undefined,extraItems:alias.extra,')
    replace_once(guard, 'binding_failure:result?.bindingFailure,',
                 'binding_failure:result?.bindingFailure,extra_items:result?.extraItems,')
    replace_once(guard, "event('stream_retry', { lease, reason, next_attempt:1, output_delivered:false });",
                 """if(reason==='gpt_response_id_changed' && result?.bindingFailure==='extra_item'){
            const {setTimeout:pause}=await import('node:timers/promises');
            await pause(5000,undefined,{signal:init.signal});
          }
          event('stream_retry', { lease, reason, next_attempt:1, output_delivered:false });""")
