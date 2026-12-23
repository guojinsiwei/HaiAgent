// Appended to the private worker's stream reader. The caller still verifies
// model, usage, function arguments, tool registration and host settlement.
function relayBinding(window) {
  const ids = [], items = new Map(), done = new Set();
  let invalid = false, content = false, boundAfterOutput = false;
  function observe(e) {
    if (lifecycle.has(e.type)) {
      const r = e.response;
      const id = r?.id;
      if (typeof id !== 'string' || !id) { invalid = true; return; }
      if (ids.at(-1) !== id) {
        if (content) boundAfterOutput = true;
        ids.push(id);
      }
      if (r.model && r.model !== model) invalid = true;
      if (id.startsWith('resp-')) {
        if (!['response.created','response.in_progress'].includes(e.type) ||
            content || r.error || r.usage || (r.output != null &&
            (!Array.isArray(r.output) || r.output.length !== 0)) ||
            (r.status && !['queued','in_progress'].includes(r.status))) invalid = true;
      }
      return;
    }
    if (!e.type.startsWith('response.')) return;
    content = true;
    const id = e.item?.id ?? e.item_id;
    if (e.response_id && e.response_id !== ids.at(-1)) invalid = true;
    if (typeof id !== 'string' || !id || done.has(id)) invalid = true;
    if (e.type === 'response.output_item.added') {
      if (items.has(id)) invalid = true;
      items.set(id, e.item.type);
    } else if (!items.has(id)) invalid = true;
    if (e.type === 'response.output_item.done') {
      if (items.get(id) !== e.item?.type) invalid = true;
      done.add(id);
    }
  }
  function confirm(final, pair) {
    if (!window || !pair || invalid || ids.length !== 2 ||
        ids[0] !== pair[0] || ids[1] !== pair[1] || final.id !== ids[1] ||
        !/^resp-\d{27}[A-Za-z0-9]{12}$/.test(ids[0]) ||
        !/^resp_[a-f0-9]{50}$/.test(ids[1]) ||
        final.model !== model || final.status !== 'completed' || final.error ||
        final.incomplete_details || !Array.isArray(final.output) || !final.output.length) return;
    const s = ids[0].slice(5,22);
    const t = Date.UTC(+s.slice(0,4),+s.slice(4,6)-1,+s.slice(6,8),+s.slice(8,10),
                       +s.slice(10,12),+s.slice(12,14),+s.slice(14,17));
    if (!Number.isFinite(window.start) || !Number.isFinite(window.headers) ||
        !(window.start <= t && t <= window.headers)) return;
    // An ID announced only at completion needs a one-to-one binding of ALL
    // streamed output items to that receipt, not just a plausible prefix.
    if (!content || items.size !== done.size || items.size !== final.output.length ||
        new Set(final.output.map(x=>x?.id)).size !== items.size ||
        !final.output.every(x=>x && done.has(x.id) && items.get(x.id) === x.type &&
          ['function_call','message','reasoning'].includes(x.type) &&
          (!x.content || (Array.isArray(x.content) && x.content.every(p=>p.type!=='refusal'))))) return;
    return {provisional:ids[0],canonical:ids[1],items:items.size,boundAfterOutput};
  }
  return {observe,confirm};
}
