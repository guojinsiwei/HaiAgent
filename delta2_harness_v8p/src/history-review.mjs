// Archived evidence has no new execution or task credit. Keep only a short
// sequence of immutable page identities, never the page contents.
import {digest} from './policy.mjs';

export function historyPage(id, offset, text, callId, scope, usage) {
  return {id,offset,chars:text.length,hash:digest(text),scope,tools:usage.tools,
    request:usage.requests,call:digest(callId)};
}

// These two explicit unknowns permit a local planning signal only. They
// never authorize execution caching, checkpoints or a completion claim.
export const reviewScope=s=>/^sha256:[0-9a-f]{64}$/.test(s) ||
  s==='unknown:incomplete_workspace_observation' || s==='unknown:dynamic_command_state';

export function appendPage(previous, page, allowUnknown=false) {
  const {id,offset,chars,scope,hash,tools,request,call}=page;
  if (!/^E[1-9]\d*$/.test(id) || !Number.isSafeInteger(offset) || offset<0 ||
      !Number.isSafeInteger(chars) || chars<1 || chars>8000 ||
      !Number.isSafeInteger(tools) || tools<1 || !Number.isSafeInteger(request) || request<1 ||
      !(allowUnknown?reviewScope(scope):/^sha256:[0-9a-f]{64}$/.test(scope)) || !/^[0-9a-f]{64}$/.test(hash) ||
      !/^[0-9a-f]{64}$/.test(call)) return [];
  const last=previous?.at(-1);
  // A search, missing receipt, metadata update or native action leaves a gap.
  if (!last || last.tools+1!==tools || last.scope!==scope || last.request>request) return [page];
  if (previous.some(p=>p.call===call)) return [];
  return [...previous.slice(-11),page];
}

export function historySignal(pages, threshold) {
  if (!pages || pages.length<=threshold) return null;
  const seen=new Map(), duplicates=[];
  for (const page of pages) {
    const key=page.id+'@'+page.offset;
    const prior=seen.get(key);
    if (prior && prior.hash===page.hash && prior.chars===page.chars && prior.request<page.request)
      duplicates.push(page);
    else duplicates.length=0;
    seen.set(key,page);
  }
  // A batch of reads from a single model response counts at most once.
  const repeats=new Set(duplicates.map(p=>p.request)).size;
  if (repeats<threshold) return null;
  const repeated=[...new Map(duplicates.map(p=>[p.id+'@'+p.offset,{id:p.id,offset:p.offset}])).values()];
  return {repeats,pages:repeated,triggerId:digest(pages)};
}
