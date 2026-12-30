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
  const args = page ? {id,offset:page.offset,limit:page.limit,...(page.field?{field:page.field}:{})} : {id};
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
  if (args.field!==undefined) {
    if(!['stdout','stderr','command'].includes(args.field))return null;
    page.field=args.field;
  }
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
      key = page.id + ':' + (page.field??'raw') + ':' + page.offset;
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

// Only collapse a whole old, tool-only round. The receipt marker must have
// been written by our single-result rewrite and still resolve to the *same*
// successful archived command. Leave any prose, denied call, failure, job,
// recent action, or ambiguous data in the native session.
export function retireArchivedCommands(entry,makeMessage) {
  const session=entry.agent.session;
  if (!entry.solverFlow || !session.isOwnSeq || !session.surface?.nodes) return;
  const nodes=session.surface.nodes.slice();
  let answers=0, rounds=0, savedChars=0;
  for(let i=nodes.length-1;i>=0;i--) {
    const event=session.eventAt(nodes[i]);
    if(!session.isOwnSeq(nodes[i])) break;
    if(event.type!=='assistant/message' || event.data.interrupted || event.surfaceOp!=='append')continue;
    if(++answers<=4)continue;
    const calls=event.data.message.content;
    if(calls.length!==1 || calls[0].type!=='tool-call' || calls[0].name!=='bash' ||
       typeof calls[0].arguments!=='string'||calls[0].arguments.length<650)continue;
    const end=nodes[i+1], receipt=session.eventAt(end);
    if(!receipt || receipt.type!=='tool/result' || receipt.surfaceOp?.op!=='replace' ||
       !session.isOwnSeq(end) || receipt.sourceEventSeqs?.length!==1 ||
       receipt.data.turn!==event.data.turn || receipt.data.step!==event.data.step)continue;
    const m=receipt.data.message;
    if(m.isError || m.toolCallId!==calls[0].id || m.content.length!==1)continue;
    const match=/^Archived receipt (E[1-9]\d*)\. Read with kz_history\(\{"id":"\1"\}\)\.$/u.exec(m.content[0].text);
    if(!match)continue;
    const id=match[1], row=entry.full.state.evidence[id];
    if(!row || row.tool!=='bash' || row.callId!==m.toolCallId || row.rawRef!=='native DSH call '+row.callId ||
       !row.complete || !row.executed || row.jobStage || row.nativeToolError || row.suspect ||
       row.failureObserved || row.exitCode!==0 || !existsSync(path.join(entry.rawDir,id+'.json')))continue;
    let args;
    try{args=JSON.parse(calls[0].arguments);}catch{continue;}
    if(!args?.command || row.command!==args.command || typeof args.command!=='string')continue;
    const note='Past bash (data only, exit 0; no task verdict). Full call and output via kz_history: '+
      JSON.stringify({id,description:String(args.description??'').slice(0,90),prefix:args.command.slice(0,120)});
    const notice=makeMessage({source:{kind:'kz-action-index',form:'notice',summary:'Archived command'},
      content:[{type:'text',text:note}]});
    session.append('user/message',notice,{sourceEventSeqs:[nodes[i],end],
      surfaceOp:{op:'replace',startSeq:nodes[i],endSeq:end}});
    savedChars+=calls[0].arguments.length+m.content[0].text.length-note.length;
    rounds++;
  }
  return rounds?{rounds,savedChars}:undefined;
}
