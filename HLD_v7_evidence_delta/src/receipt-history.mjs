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
  const args = page ? {id,offset:page.offset} : {id};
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
    let args;
    try { args = JSON.parse(call.arguments); } catch { return null; }
    if (!/^E[1-9]\d*$/u.test(args?.id) || args.query !== undefined || args.turn !== undefined ||
        !Number.isSafeInteger(args.offset ?? 0) || (args.offset ?? 0) < 0 || !hasArchive(args.id)) return null;
    return compactDeliveredMessage(message, () => null, {id:args.id, offset:args.offset ?? 0});
  }
  // The host sequence stored in each receipt lies after the original tool/call
  // and no later than its result. A provider may reuse a callId in a later step.
  const matches = (byCall.get(call.callId) ?? []).filter(row => row.tool === call.name &&
    Number.isSafeInteger(row.turn) && row.turn > callEvent.seq && row.turn <= event.seq);
  const id = matches.length === 1 ? matches[0].id : null;
  return id && hasArchive(id) ? compactDeliveredMessage(message, () => id) : null;
}

export function retireDeliveredReceipts(entry) {
  const session = entry.agent.session;
  if (!Array.isArray(session.surface?.nodes) || typeof session.eventAt !== 'function' ||
      typeof session.append !== 'function') return;
  const nodes = session.surface.nodes;
  const lastAnswer = nodes.findLast(seq => {
    const event = session.eventAt(seq);
    return event?.type === 'assistant/message' && !event.data.interrupted;
  });
  if (lastAnswer === undefined) return;

  const receipts = indexNativeReceipts(Object.values(entry.full.state.evidence));
  const hasArchive = id => existsSync(path.join(entry.rawDir, id + '.json'));
  for (const seq of nodes) {
    if (seq === lastAnswer) break;
    if (seq > lastAnswer || session.isOwnSeq?.(seq) === false) continue;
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
