// Reconcile a single RelayCore placeholder with the authoritative completion.
// Keep the ordinary single-ID parser and its independent tool checks intact.
function g2Binding(window) {
  const ids=[], starts=new Map(), ends=new Map(), deltas=new Map(), seen=new Set();
  const indices=new Map(), collisions=[];
  let bad, content=false, boundAfterOutput=false;
  const fail=why=>{bad??=why;};
  const validTypes=new Set(['reasoning','message','function_call']);
  function observe(e) {
    if (lifecycle.has(e.type)) {
      const r=e.response;
      if (!r?.id) return fail('missing_id');
      if (ids.at(-1)!==r.id) {
        if(content)boundAfterOutput=true;
        ids.push(r.id);
      }
      if (r.model && r.model!==model) fail('wrong_model');
      if (r.id.startsWith('resp-')) {
        if (!['response.created','response.in_progress'].includes(e.type) ||
            r.error || (r.usage && r.usage.total_tokens!==0) ||
            (r.output!=null && (!Array.isArray(r.output)||r.output.length)) ||
            (r.status && !['queued','in_progress'].includes(r.status))) fail('nonempty_placeholder');
      }
      return;
    }
    if (!e.type.startsWith('response.')) return;
    content=true;
    if(e.response_id)seen.add(e.response_id);
    const item=e.item, id=item?.id??e.item_id;
    if (e.type.includes('refusal') || e.part?.type==='refusal') fail('refusal');
    if (e.type==='response.output_item.added' || e.type==='response.output_item.done') {
      if (!validTypes.has(item?.type)||!label(id)) return fail('unknown_item');
      if (ends.has(id)) fail('duplicate_or_late_item');
      if (e.type==='response.output_item.added') {
        if(starts.has(id)) fail('duplicate_start');
        starts.set(id,item);
      } else {
        if (starts.has(id)&&starts.get(id).type!==item.type) fail('type_changed');
        ends.set(id,item);
      }
    }
    if (e.type==='response.output_text.delta') {
      if (!label(id)||typeof e.delta!=='string'||ends.has(id)) return fail('unbound_delta');
      deltas.set(id,(deltas.get(id)??'')+e.delta);
    }
    if (e.output_index!==undefined && (item || e.type.startsWith('response.function_call_arguments.'))) {
      const slot=indices.get(e.output_index);
      const type=item?.type??'function_call';
      if (slot && slot.id!==id) collisions.push([slot.type,type]);
      indices.set(e.output_index,{type,id});
    }
  }
  function confirm(final,pair,toolIssue) {
    if (bad) return;
    if (!window || !pair || ids.length!==2 || ids[0]!==pair[0] || ids[1]!==pair[1] ||
        ids[1]!==final.id || [...seen].some(x=>!ids.includes(x)) ||
        !/^resp-\d{27}[A-Za-z0-9]{12}$/.test(ids[0]) ||
        !/^resp_[a-f0-9]{50}$/.test(ids[1])) return fail('unverified_ids');
    const s=ids[0].slice(5,22);
    const t=Date.UTC(+s.slice(0,4),+s.slice(4,6)-1,+s.slice(6,8),+s.slice(8,10),
                     +s.slice(10,12),+s.slice(12,14),+s.slice(14,17));
    if (!(Number.isFinite(window.start)&&Number.isFinite(window.headers)&&
          window.start<=t && t<=window.headers)) return fail('timestamp');
    if (final.model!==model || final.status!=='completed' || final.error ||
        final.incomplete_details || !Array.isArray(final.output) || !final.output.length)
      return fail('bad_terminal');
    const output=final.output, byId=new Map(output.map(x=>[x?.id,x]));
    if (byId.size!==output.length || !output.every(x=>label(x?.id)&&validTypes.has(x.type)))
      return fail('invalid_terminal_item');
    // Reasoning summaries may be absent from completed.output or occupy the
    // same provisional index as the sole call. They cannot authorize a tool.
    for(const [id,x] of [...starts,...ends]) {
      if(x.type==='reasoning'&&!byId.has(id))continue;
      if (byId.get(id)?.type!==x.type) return fail('extra_item');
    }
    if ([...deltas.keys()].some(id=>byId.get(id)?.type!=='message')) return fail('extra_text');
    const actionable=output.filter(x=>x.type!=='reasoning');
    if(actionable.length!==1) return fail('nonunique_delivery');
    const item=actionable[0], done=ends.get(item.id);
    if (!done || done.type!==item.type) return fail('missing_done');
    if (item.type==='message') {
      const text=m=>Array.isArray(m.content)&&m.content.length &&
        m.content.every(p=>p?.type==='output_text'&&typeof p.text==='string')
          ?m.content.map(p=>p.text).join(''):null;
      const t=text(item);
      if(!t || text(done)!==t || (deltas.has(item.id)&&deltas.get(item.id)!==t) ||
         (item.role && item.role!=='assistant') || (done.role && done.role!=='assistant'))
        return fail('text_disagrees');
    } else {
      const start=starts.get(item.id);
      if(!start || ![start,done].every(x=>x.call_id===item.call_id&&x.name===item.name&&
          x.namespace===item.namespace) || !sameArguments(done.arguments,item.arguments))
        return fail('unverified_call');
    }
    let fixIndex=false;
    if(toolIssue) {
      fixIndex=item.type==='function_call' && toolIssue.issues.length===1 &&
        toolIssue.issues[0]==='index_conflict' && toolIssue.started===1 &&
        toolIssue.done===1 && toolIssue.terminal===1 && collisions.length>0 &&
        collisions.every(p=>p.includes('reasoning')&&p.includes('function_call'));
      if(!fixIndex)return fail('unsafe_tool');
    }
    return {provisional:ids[0],canonical:ids[1],items:actionable.length,
      boundAfterOutput,kind:item.type,fixIndex};
  }
  return {observe,confirm,get rejection(){return bad;}};
}

// Deliver only matched messages or calls when the intermediary renumbers
// a response. Derive SDK events from the metered final, never from deltas.
function canonicalEvents(final) {
  const events=[];
  const push=(type,fields)=>events.push({type,sequence_number:events.length,...fields});
  push('response.created',{response:{...final,output:[],status:'in_progress',usage:null}});
  final.output.forEach((item,output_index)=>{
    const data={output_index,item_id:item.id};
    if(item.type==='message') {
      push('response.output_item.added',{output_index,item:{...item,status:'in_progress',content:[]}});
      item.content.forEach((part,content_index)=>{
        const key={...data,content_index};
        push('response.content_part.added',{...key,part:{...part,text:''}});
        push('response.output_text.delta',{...key,delta:part.text});
        push('response.output_text.done',{...key,text:part.text});
        push('response.content_part.done',{...key,part});
      });
    } else if(item.type==='reasoning') {
      push('response.output_item.added',{output_index,item:{...item,summary:[]}});
    }
    // The deployed SDK creates calls on output_item.done. No provisional tool.
    push('response.output_item.done',{output_index,item});
  });
  push('response.completed',{response:final});
  return events.map(e=>'event: '+e.type+'\ndata: '+JSON.stringify(e)+'\n\n').join('');
}
