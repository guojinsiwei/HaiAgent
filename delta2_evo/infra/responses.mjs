// Trusted host only. No default network client, credentials, or process-wide fetch patch.
import { AsyncLocalStorage } from 'node:async_hooks';
import { createHash } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { isIPv4 } from 'node:net';
import { completedStream, endpoint, gptIdleMs, idleWatchdog, label, model } from './stream.mjs';
export { endpoint, model };
export const gptRequestScope = new AsyncLocalStorage();
const transient = new Set(['gpt_failed_transient_metered','gpt_invalid_sse_json']);
const protocol = new Set(['gpt_response_id_changed','invalid_gpt_tool_arguments']);
const policyError = code => typeof code==='string' &&
  /(?:^|[_-])(?:policy|content_filter|content_blocked|safety|moderation)(?:$|[_-])/i.test(code);

function mayRetry(request,result,reason) {
  // Only local function calls can be proven free of external side effects.
  // Never retry hosted tools, an incomplete response or an unmetered failure.
  if(!result || result.reject!==reason || result.final.model!==model || result.identity.model!==model ||
     (request.tools!=null && (!Array.isArray(request.tools)||request.tools.some(t=>t?.type!=='function'))))
    return false;
  if(transient.has(reason))return true;
  const f=result.final;
  return protocol.has(reason)&&f.status==='completed'&&!f.error&&!f.incomplete_details&&
    !result.toolIssue?.issues.includes('unsupported_tool')&&
    Array.isArray(f.output)&&f.output.every(x=>['function_call','message','reasoning'].includes(x?.type) &&
      (x.type!=='function_call'||request.tools?.some(t=>t.name===x.name)) &&
      (x.content==null||Array.isArray(x.content)&&x.content.every(part=>part?.type!=='refusal')));
}

// Same receipt structure as timing_ingress.py. Reuse only on the attesting host.
function checkRoute(proof, proxy, peer) {
  const age = Date.now() - Date.parse(proof?.utc);
  const sources = new Set(['https://ipinfo.io/' + peer + '/json', 'https://ipwho.is/' + peer]);
  const origins = proof?.origins;
  const { hostname } = new URL(endpoint);
  if (!isIPv4(peer) || proof.peer !== peer || proof.endpoint !== endpoint || proof.host !== hostname ||
      proof.fallback !== false || !['TLSv1.2','TLSv1.3'].includes(proof.tls) ||
      !(age >= 0 && age <= 3 * 3600_000) || !(proof.http_head >= 200 && proof.http_head < 500) ||
      [408,429].includes(proof.http_head) || !Array.isArray(origins) || !origins.length ||
      !origins.every(o => sources.delete(o.source) &&
        ((o.country === 'CN' && ['Guangzhou','Shenzhen','Zhuhai','Dongguan','Foshan'].includes(o.city)) ||
         (o.country === 'GB' && o.city === 'London'))) ||
      sources.size || origins[0].country !== origins[1].country ||
      proxy?.peer !== peer || proxy.endpoint !== endpoint || proxy.fallback !== false ||
      typeof proxy.post !== 'function') throw Error('unverified_model_route');
}

const safeText = (value, key) => typeof value === 'string' ? label(value
  .replaceAll(key, '[redacted]').replace(/\b(?:sk-|rk-)[\w-]+/gi, '[redacted]')
  .replace(/\bBearer\s+[^\s"']+/gi, 'Bearer [redacted]')
  .replace(/((?:api[-_]?key|password|token|secret|authorization)\s*[:=]\s*)[^\s"']+/gi, '$1[redacted]')
  .replace(/[\r\n\t]+/g, ' ')) : null;

export function createResponsesGuard({ directory, experiment, task, arm, key, budget, ingress, proxy,
  idleMs = gptIdleMs, maxRequests = 400 }) {
  const peer = ingress?.peer;
  checkRoute(ingress, proxy, peer);
  if (![directory, experiment, task, arm, key].every(label) ||
      typeof budget?.reserve !== 'function' || typeof budget.settle !== 'function' ||
      !Number.isSafeInteger(maxRequests) || maxRequests < 1 || maxRequests > 400 ||
      !Number.isInteger(idleMs) || idleMs < 1 || idleMs > gptIdleMs) throw Error('missing_transport_configuration');
  // One fresh audit directory per attempt. Never silently restart after an uncertain charge.
  if (['provider-stop.json','budget-stop.json','gpt-settlement.jsonl','route.jsonl'].some(file=>existsSync(join(directory,file))))
    throw Error('transport_directory_already_used');
  writeFileSync(join(directory,'provider-events.jsonl'), '', {flag:'wx', mode:0o600});
  const record = (file, data) => appendFileSync(join(directory, file+'.jsonl'),
    JSON.stringify({ time: Date.now()/1000, experiment, task, arm, ...data })+'\n', {mode:0o600});
  const event = (name, data) => record('provider-events', { event:name, ...data });
  const leases = new Set();
  const scrub = value => safeText(value,key);
  let blocked = false, admitted = 0;

  async function guarded(input, init) {
    const ctx = gptRequestScope.getStore();
    const url = typeof input === 'string' ? input : input?.href ?? input?.url;
    const headers = new Headers(init?.headers);
    if (url !== endpoint || headers.get('authorization') !== 'Bearer '+key ||
        init?.method?.toUpperCase() !== 'POST') throw Error('gpt_route_credentials_mismatch');
    if (!label(ctx?.role) || ctx.role === 'monitor' || !Number.isSafeInteger(ctx.number) || ctx.number < 0)
      throw Error('invalid_dsh_request_scope');
    const request = JSON.parse(init.body);
    if (request.model !== model || request.stream !== true || !Number.isSafeInteger(request.max_output_tokens) ||
        request.max_output_tokens < 1 || request.max_output_tokens > 16384) throw Error('invalid_gpt_request_shape');
    request.store = false;
    request.reasoning = {...request.reasoning, effort:'low'};
    delete request.temperature;
    headers.delete('content-length');
    const body=JSON.stringify(request);
    const requestHash=createHash('sha256').update(body).digest('hex');
    let retryOf=null;
    for (let attempt=0; ; attempt++) {
      if (blocked) throw Error('gpt_request_admission_closed');
      init.signal?.throwIfAborted();
      checkRoute(ingress, proxy, peer);
      // DSH tracks logical streams. A second metered POST needs a physical request slot too.
      if (++admitted > maxRequests) throw Error('physical_request_limit');
      const lease = await budget.reserve(endpoint, { signal:init.signal,
        body:JSON.stringify({ model, max_tokens:request.max_output_tokens }) });
      if (!label(lease) || leases.has(lease)) throw Error('invalid_budget_lease');
      leases.add(lease);
      event('request', { lease, attempt, retryOf, request_hash:requestHash, requested_model:model, endpoint, peer, role:ctx.role, logical_request:ctx.number });
      record('route', { event:'request', model, lease, attempt });
      record('route', { event:'request_shape', model, lease, stream:true, max_tokens:request.max_output_tokens,
        thinking:'low', tool_count:request.tools?.length ?? 0 });
      const watch = idleWatchdog(init.signal, idleMs);
      const started=performance.now();
      let last=started, maxGap=0, chunks=0;
      const progress=()=>{
        const now=performance.now();
        maxGap=Math.max(maxGap,now-last);
        last=now;
        watch.pulse();
      };
      let upstream, result, failure;
      try {
        if (blocked) throw Error('gpt_request_admission_closed');
        checkRoute(ingress, proxy, peer);
        watch.signal.throwIfAborted();
        upstream = await proxy.post({ endpoint, peer, lease, signal:watch.signal, headers,
          body, redirect:'error' });
        progress();
        const requestId = scrub(upstream.headers.get('x-request-id') ?? upstream.headers.get('request-id'));
        event('response_headers', { lease, status:upstream.status, ids:{'x-request-id':requestId} });
        if (!upstream.ok) {
          const provider = await upstream.json().catch(() => null);
          throw Object.assign(Error('gpt_http_'+upstream.status), {providerError:provider?.error});
        }
        result = await completedStream(upstream,()=>{chunks++;progress();});
        if(!result.reject&&result.final.output.some(item=>item?.type==='function_call'&&
           !request.tools?.some(t=>t.type==='function'&&t.name===item.name))){
          result.reject='unregistered_gpt_tool';
          result.body=null;
        }
      } catch (error) {
        failure = error;
      } finally { watch.close(); }
      const identity = result?.identity ?? failure?.identity;
      const status = upstream?.status ?? null;
      const version = scrub(identity?.model_version ?? upstream?.headers?.get('x-model-version'));
      const snapshot = scrub(identity?.model_snapshot ?? upstream?.headers?.get('x-model-snapshot'));
      const returned = scrub(identity?.model);
      event('llm_identity', { lease, status, returned_model:returned,
        returned_model_status:returned?'disclosed':'not_disclosed', model_version:version, model_snapshot:snapshot,
        model_version_status:version||snapshot?'disclosed':'not_disclosed',
        system_fingerprint:scrub(identity?.system_fingerprint ?? upstream?.headers?.get('x-system-fingerprint')) });
      const error = failure?.providerError ?? result?.final.error;
      const reason = policyError(error?.code)||policyError(error?.type) ? 'gpt_policy_refusal' :
        watch.expired() ? 'gpt_stream_idle_timeout' : init.signal?.aborted ? 'gpt_caller_cancelled' :
        result ? result.reject : (/^(?:gpt_|invalid_gpt_|expected_responses_)\w+$/.test(failure?.message)
          ? failure.message : 'gpt_stream_transport_error');
      const diagnostic = { error_code:scrub(error?.code), error_message:scrub(error?.message ?? error),
        response_id:scrub(result?.final.id ?? failure?.receipt?.response_id),
        conflicting_ids:(result?.conflictingIds??failure?.conflictingIds)?.map(scrub),
        usage_state:result?.usage?'known':failure?.receipt?.usage_state??'missing',
        tool_issue:result?.toolIssue??undefined,
        elapsed_ms:Math.round(performance.now()-started), body_chunks:chunks,
        max_idle_ms:Math.round(Math.max(maxGap,performance.now()-last)), idle_limit_ms:idleMs,
        sse_damage:result?.damage ?? failure?.receipt?.sse_damage };
      const usage = result?.usage ?? null;
      const tokens = usage && Object.values(usage).reduce((sum,n)=>sum+n,0);
      record('gpt-settlement', { lease, status:result?.final.status ?? failure?.receipt?.event ?? 'unknown',
        model:returned, usage, rejected:reason, ...diagnostic });
      event('response', { lease, status, code:reason, complete:!reason, ...diagnostic });
      event('settlement_attempt', { lease, tokens, usage_known:!!usage });
      if (!usage) {
        event('reconciliation_required', { lease, reason, output_delivered:false });
        try { await budget.settle(lease, null); }
        catch (e) { if (e.message !== 'usage_unavailable') throw e; }
        throw Error(reason);
      }
      try {await budget.settle(lease,usage);}
      catch(error) {
        event('reconciliation_required',{lease,reason:'settlement_unconfirmed',output_delivered:false});
        throw error;
      }
      event('settlement_accepted', { lease, tokens, usage });
      if (reason) {
        // No SDK saw a byte. Discard the whole reply and regenerate once,
        // with a fresh lease, only after host settlement of this exact POST.
        if (!attempt && !blocked && !init.signal?.aborted &&
            status===200 && mayRetry(request,result,reason)) {
          if(admitted>=maxRequests)throw Error('physical_request_limit');
          event('stream_retry', { lease, reason, next_attempt:1, output_delivered:false });
          retryOf=lease;
          continue;
        }
        throw Error(reason);
      }
      init.signal?.throwIfAborted();
      if(blocked)throw Error('gpt_request_admission_closed');
      const out = new Headers(upstream.headers);
      out.delete('content-length');
      out.delete('content-encoding');
      const response = new Response(result.body,{headers:out,status});
      event('release', {lease});
      return response;
    }
  }
  return async (...args) => {
    if (blocked) throw Error('gpt_request_admission_closed');
    try { return await guarded(...args); }
    catch (e) {
      if(!blocked) {
        blocked = true;
        const kind=e.message==='gpt_policy_refusal'?'policy':'protocol';
        writeFileSync(join(directory,'provider-stop.json'), JSON.stringify({kind,reason:scrub(e.message)}), {mode:0o600});
      }
      throw e;
    }
  };
}

// Count each physical POST (including a billed retry) exactly once. Never impute missing usage.
export function readTransport(directory,{requireHost=false}={}) {
  const records = readFileSync(join(directory,'provider-events.jsonl'), 'utf8').trim().split(/\r?\n/u)
    .filter(Boolean).map(line=>JSON.parse(line));
  const {experiment, task, arm} = records[0] ?? {};
  const requests = new Map(), versions = new Map(), roles = Object.create(null);
  let ok = !!records.length && !['provider-stop.json','budget-stop.json'].some(file=>existsSync(join(directory,file)));
  for (const row of records) {
    if (!label(row.lease) || row.experiment !== experiment || row.task !== task || row.arm !== arm)
      throw Error('mixed_transport_receipts');
    if (row.event === 'request') {
      if (requests.has(row.lease)) throw Error('duplicate_lease');
      if(row.retryOf && !requests.get(row.retryOf)?.stream_retry)throw Error('invalid_retry_receipt');
      requests.set(row.lease,Object.create(null));
    }
    const request = requests.get(row.lease);
    if (!request || request[row.event]) throw Error('invalid_transport_receipt');
    if((row.event==='stream_retry'||row.event==='release')&&!request.settlement_accepted)
      throw Error('delivery_before_settlement');
    request[row.event] = row;
  }
  const unsettled = [], retried = new Set(), logical=new Set();
  for (const {request:q} of requests.values()) {
    if (q.attempt===0 && q.retryOf===null) {
      const id=JSON.stringify([q.role,q.logical_request]);
      if(logical.has(id))throw Error('duplicate_logical_request');
      logical.add(id);
      continue;
    }
    const prior = requests.get(q.retryOf);
    if (q.attempt!==1 || prior?.request.attempt!==0 || !prior.stream_retry || prior.release ||
        !prior.settlement_accepted || prior.reconciliation_required || prior.response?.complete!==false ||
        prior.stream_retry.output_delivered!==false || prior.stream_retry.next_attempt!==1 ||
        prior.stream_retry.reason!==prior.response.code ||
        !(transient.has(prior.response.code)||protocol.has(prior.response.code)) ||
        prior.request.request_hash!==q.request_hash || prior.request.peer!==q.peer ||
        retried.has(q.retryOf) || q.role!==prior.request.role || q.logical_request!==prior.request.logical_request)
      throw Error('invalid_retry_receipt');
    retried.add(q.retryOf);
  }
  let tokens = 0;
  for (const [lease, rec] of requests) {
    const {request:q, llm_identity:id, settlement_accepted:paid, settlement_attempt:attempt} = rec;
    const role = roles[q.role] ??= {requests:0,tokens:0};
    role.requests++;
    if (!paid) { unsettled.push(lease); ok=false; }
    else {
      const counters = ['input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens']
        .map(k=>paid.usage?.[k]);
      if (!attempt?.usage_known || !Number.isSafeInteger(paid.tokens) || attempt.tokens!==paid.tokens ||
          counters.some(n=>!Number.isSafeInteger(n)||n<0) || counters.reduce((a,b)=>a+b,0)!==paid.tokens)
        throw Error('invalid_usage_receipt');
      tokens+=paid.tokens;
      role.tokens+=paid.tokens;
    }
    if (!id || !rec.response_headers || q.endpoint !== endpoint || q.requested_model !== model ||
        !label(q.role) || !Number.isSafeInteger(q.logical_request) || !label(q.peer) ||
        (id.returned_model && id.returned_model!==model) ||
        rec.reconciliation_required || !!rec.stream_retry!==retried.has(lease) ||
        !(rec.release && rec.response?.complete && !rec.response.code || retried.has(lease))) ok=false;
    const identity = {role:q.role, requested:q.requested_model, returned:id?.returned_model ?? null, endpoint:q.endpoint,
      version:id?.model_version ?? null, snapshot:id?.model_snapshot ?? null, fingerprint:id?.system_fingerprint ?? null};
    const hash = JSON.stringify(identity);
    if (!versions.has(hash)) versions.set(hash,{...identity,count:0});
    versions.get(hash).count++;
  }
  if(requireHost)checkHost(directory,requests);
  return {experiment,task,arm,ok:ok && Number.isSafeInteger(tokens) && tokens>0,requests:requests.size,retries:retried.size,
    tokens,versions:[...versions.values()],leases:[...requests.keys()],unsettled,roles};
}

// Training admission requires the host's own observation of each bill, including
// discarded responses. The host and worker are two views of the same payment.
function checkHost(directory,requests) {
  const states=new Map();
  const order=['reserved','headers','terminal','settled'];
  for(const line of readFileSync(join(directory,'host-ledger.jsonl'),'utf8').trim().split(/\r?\n/)) {
    const row=JSON.parse(line);
    const rec=requests.get(row.lease), i=states.get(row.lease)??0;
    if(!rec || i>=order.length || row.event!==order[i] || row.peer!==rec.request.peer ||
       (i===0 && row.model!==model) ||
       (i===1 && row.status!==rec.response_headers?.status) ||
       (i===2 && (!row.response_id || row.response_id!==rec.response?.response_id ||
           (row.model && row.model!==rec.llm_identity?.returned_model))) ||
       (i>=2 && (!row.usage || !isDeepStrictEqual(row.usage,rec.settlement_accepted?.usage))))
      throw Error('host_ledger_mismatch');
    states.set(row.lease,i+1);
  }
  if(states.size!==requests.size || [...states.values()].some(i=>i!==order.length))
    throw Error('incomplete_host_ledger');
}
