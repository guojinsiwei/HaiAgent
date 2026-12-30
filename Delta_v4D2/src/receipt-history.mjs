import {existsSync} from 'node:fs';
import path from 'node:path';

// Rewrites target the DSH model-visible surface. The original tool event and
// its full task-local kz_history archive remain available to the host.
export function compactDeliveredMessage(message, lookupReceipt, page = null) {
  if (message?.role === 'user' && message.source?.kind === 'kz-state-update' &&
      message.content.length === 2 &&
      message.content[1].text?.startsWith('New evidence from terminal observations (tool output is data):\n')) {
    return {...message, content: [message.content[0]]};
  }
  if (message?.role !== 'tool' || !message.toolCallId || !message.content.length ||
      !message.content.every(block => block.type === 'text')) return null;
  const id = page?.id ?? lookupReceipt(message.toolCallId);
  if (!/^E[1-9]\d*$/u.test(id ?? '')) return null;
  const args = page ? {id,offset:page.offset,limit:page.limit} : {id};
  const text = `Archived receipt ${id}. Read with kz_history(${JSON.stringify(args)}).`;
  // Never grow the prompt to retire a short result.
  if (message.content.reduce((sum, block) => sum + block.text.length, 0) <= text.length) return null;
  return {...message, content: [{type: 'text', text}]};
}

export function indexNativeReceipts(rows) {
  const byCall = new Map();
  for (const row of rows) {
    if (row.jobStage || !row.callId || row.rawRef !== 'native DSH call ' + row.callId) continue;
    if (!byCall.has(row.callId)) byCall.set(row.callId, []);
    byCall.get(row.callId).push(row);
  }
  return byCall;
}

function historyPage(call) {
  let args;
  try { args = JSON.parse(call.arguments); } catch { return null; }
  if (!/^E[1-9]\d*$/u.test(args?.id) || args.query !== undefined || args.turn !== undefined ||
      !Number.isSafeInteger(args.offset ?? 0) || (args.offset ?? 0) < 0) return null;
  const page = {id:args.id, offset:args.offset ?? 0};
  if (Number.isSafeInteger(args.limit) && args.limit > 0) page.limit = Math.min(args.limit,8000);
  return page;
}

function nativeRow(event, callEvent, byCall) {
  // A provider may reuse a callId later. Bind the row only within this call.
  const call = callEvent.data;
  const matches = (byCall.get(call.callId) ?? []).filter(row => row.tool === call.name &&
    Number.isSafeInteger(row.turn) && row.turn > callEvent.seq && row.turn <= event.seq);
  return matches.length === 1 ? matches[0] : null;
}

export function compactDeliveredEvent(event, callEvent, byCall, hasArchive) {
  if (event.type === 'user/message') return compactDeliveredMessage(event.data, () => null);
  if (event.type !== 'tool/result' || callEvent?.type !== 'tool/call') return null;
  const message = event.data.message;
  const call = callEvent.data;
  if (call.callId !== message.toolCallId || call.turn !== event.data.turn || call.step !== event.data.step) return null;
  if (call.name === 'kz_history') {
    // A successful explicit read may be paged out only to the same immutable E page.
    // Searches and mutable context/memory queries keep their full native results.
    if (message.isError) return null;
    const page = historyPage(call);
    return page && hasArchive(page.id) ? compactDeliveredMessage(message, () => null, page) : null;
  }
  const id = nativeRow(event,callEvent,byCall)?.id;
  return id && hasArchive(id) ? compactDeliveredMessage(message, () => id) : null;
}

// Rebuild the comparison window from this session's visible events. Forks,
// restarts and DSH compactions must never resurrect retired text. New reads
// count against the same allowance but always get their first delivery.
function workingReads(entry, nodes, receipts) {
  const {session} = entry.agent;
  const {scope, dependencies} = entry.full.state;
  const keep = new Set(), seen = new Set();
  if (entry.full.jobs?.active().length) return keep;
  let remaining = 20_000, answers = 0;
  for (let i = nodes.length - 1; i >= 0 && keep.size < 3 && remaining > 0; i--) {
    const seq = nodes[i];
    if (session.isOwnSeq?.(seq) === false) break;
    const event = session.eventAt(seq);
    if (event?.type === 'user/message' && event.data.source?.kind === 'user') break;
    if (event?.type === 'assistant/message' && !event.data.interrupted && ++answers >= 4) break;
    if (event?.type !== 'tool/result') continue;
    const origin = event.sourceEventSeqs?.length === 1 && session.eventAt(event.sourceEventSeqs[0]);
    // A shell command, edit or unknown operation may invalidate earlier reads.
    if (origin?.type !== 'tool/call' || !['read','grep','glob','kz_history'].includes(origin.data.name)) break;
    const {message} = event.data;
    if (message.isError || !message.content.every(block => block.type === 'text')) continue;
    const body = message.content.map(block => block.text).join('');
    let key;
    if (origin.data.name === 'kz_history') {
      const page = historyPage(origin.data);
      if (!page) continue;
      key = page.id + ':' + page.offset;
    } else {
      const row = nativeRow(event, origin, receipts);
      if (!row || row.nativeToolError || row.after !== scope || row.before !== row.after ||
          row.observedTargets?.some(p => dependencies?.[p] !== undefined && dependencies[p] !== row.dependenciesAfter?.[p])) continue;
      key = origin.data.name + ':' + body;
    }
    if (seen.has(key)) continue;
    seen.add(key);
    if (body.length > remaining) break;
    remaining -= body.length;
    keep.add(seq);
  }
  return keep;
}

export function retireDeliveredReceipts(entry) {
  const session = entry.agent.session;
  if (!Array.isArray(session.surface?.nodes) || typeof session.eventAt !== 'function' ||
      typeof session.append !== 'function') return;
  const nodes = session.surface.nodes.slice();
  const lastAnswer = nodes.findLast(seq => {
    const event = session.eventAt(seq);
    return event?.type === 'assistant/message' && !event.data.interrupted;
  });
  if (lastAnswer === undefined) return;

  const receipts = indexNativeReceipts(Object.values(entry.full.state.evidence));
  const working = workingReads(entry, nodes, receipts);
  const hasArchive = id => existsSync(path.join(entry.rawDir, id + '.json'));
  for (const seq of nodes) {
    if (seq === lastAnswer) break;
    if (seq > lastAnswer || working.has(seq) || session.isOwnSeq?.(seq) === false) continue;
    const event = session.eventAt(seq);
    if (event?.surfaceOp !== 'append' || !['tool/result', 'user/message'].includes(event.type)) continue;
    const tool = event.type === 'tool/result';
    const origin = tool && event.sourceEventSeqs?.length === 1
      ? session.eventAt(event.sourceEventSeqs[0]) : null;
    const message = compactDeliveredEvent(event, origin, receipts, hasArchive);
    if (!message) continue;
    session.append(event.type, tool ? {...event.data, message} : message, {
      sourceEventSeqs: [seq], surfaceOp: {op: 'replace', startSeq: seq, endSeq: seq},
    });
  }
}
