// Encode Solver panel updates against a visible, bounded chain of prior messages.
const windowInstruction=' For evidence_window, keep only the listed previous evidence IDs in order, then append the supplied rows.';
const routeInstruction=' For route_progress, only the named active route\'s executions count changed. It counts dispatched actions; judge progress and switching by the supplied route criteria.';

function orderedIds(rows) {
  if(!Array.isArray(rows) || !rows.length)return null;
  const ids=[];
  let last=0;
  for(const row of rows) {
    if(typeof row?.id!=='string'||!/^E[1-9]\d*$/u.test(row.id))return null;
    const number=Number(row.id.slice(1));
    if(!Number.isSafeInteger(number)||number<=last)return null;
    ids.push(row.id);
    last=number;
  }
  return ids;
}

function shiftedEvidence(previous, current) {
  const oldIds=orderedIds(previous), newIds=orderedIds(current);
  if(!oldIds||!newIds)return null;
  const start=oldIds.indexOf(newIds[0]);
  if(start<0)return null;
  const keep=oldIds.slice(start);
  if(keep.length>=current.length)return null;
  // A matching receipt ID alone is insufficient: a later view can change
  // clipping, job status, or the exit/error details for the same evidence.
  if(!keep.every((id,i)=>id===newIds[i] &&
       JSON.stringify(previous[start+i])===JSON.stringify(current[i])))return null;
  return {keep, append:current.slice(keep.length)};
}

function routeProgress(previous,current) {
  const old=previous?.active_route, route=current?.active_route;
  if(!old || !route || current.enabled!==true || current.phase!=='solving' ||
      current.pending!==null || current.last_error || old.id!==route.id ||
      typeof route.id!=='string' || !/^D[1-9]\d*$/u.test(route.id) ||
      !Number.isSafeInteger(old.executions) || old.executions<0 ||
      !Number.isSafeInteger(route.executions) || route.executions<=old.executions ||
      typeof route.progress_signal!=='string' || typeof route.abandon_when!=='string')return null;
  // Compare the entire view, including any new or unknown fields. A changed
  // hypothesis, instruction, memory, route window or pending replan must be sent.
  const advanced={...previous,active_route:{...old,executions:route.executions}};
  if(JSON.stringify(advanced)!==JSON.stringify(current))return null;
  const {id,executions,progress_signal,abandon_when}=route;
  return {id,executions,progress_signal,abandon_when};
}

export function encodePanelUpdate(previousText, currentText) {
  if (previousText === currentText) return {kind:'unchanged', text:''};
  if (previousText) {
    const previous = JSON.parse(previousText);
    const current = JSON.parse(currentText);
    const replace = Object.fromEntries(Object.entries(current).filter(([key, value]) =>
      !Object.hasOwn(previous, key) || JSON.stringify(previous[key]) !== JSON.stringify(value)));
    const remove = Object.keys(previous).filter(key => !Object.hasOwn(current, key));
    let delta={replace,remove};
    let text=JSON.stringify(delta), instructions='';
    // The two shortcuts are independent. Count the additional model-facing
    // instruction in the saving before replacing either section.
    const tryShortcut=(section,field,value,instruction)=>{
      if(!value)return;
      const sections={...delta.replace};
      delete sections[section];
      const alternative={...delta,replace:sections,[field]:value};
      const encoded=JSON.stringify(alternative);
      if(encoded.length+instruction.length>=text.length)return;
      delta=alternative;
      text=encoded;
      instructions+=instruction;
    };
    if(Object.hasOwn(replace,'evidence')) {
      tryShortcut('evidence','evidence_window',shiftedEvidence(previous.evidence,replace.evidence),windowInstruction);
    }
    if(Object.hasOwn(replace,'semantic_planner')) {
      tryShortcut('semantic_planner','route_progress',routeProgress(previous.semantic_planner,replace.semantic_planner),routeInstruction);
    }
    if(text.length+instructions.length+200<currentText.length)
      return {kind:'delta',text,instructions,...(delta.evidence_window?{evidenceWindow:true}:{})};
  }
  return {kind:'full', text:currentText};
}

export function panelChainVisible(session, ids) {
  if (!ids?.length) return false;
  let index = 0;
  for (const seq of session.surface.nodes) {
    const event = session.eventAt(seq);
    if (event?.type === 'user/message' && event.data.source?.kind === 'kz-state-update' &&
        event.data.id === ids[index] && ++index === ids.length) return true;
  }
  return false;
}

// The previous answer has consumed this chain. Rebase its final message in
// place, before encoding the next patch. Neither a queued message nor a
// provider acknowledgement is required to keep a complete visible anchor.
export function foldDeliveredPanels(entry) {
  const session = entry.agent.session, chain = entry.panelChain;
  if (!chain?.ids?.length || !Array.isArray(session.surface?.nodes) ||
      typeof session.isOwnSeq !== 'function' || typeof session.append !== 'function') return;
  const panels = [];
  let acknowledged = 0;
  for (const seq of session.surface.nodes) {
    if (!session.isOwnSeq(seq)) continue;
    const event = session.eventAt(seq);
    if (event?.type === 'assistant/message' && !event.data.interrupted &&
        event.surfaceOp === 'append') acknowledged = panels.length;
    if (event?.type !== 'user/message' || event.data.source?.kind !== 'kz-state-update') continue;
    const {content, source} = event.data;
    // Never fold pending receipt bodies, custom notices, or host summaries.
    if (content.length !== 1 || content[0].type !== 'text' ||
        !['Full KZ panel','KZ panel changes'].includes(source.summary)) return;
    panels.push(event);
  }
  if (!panels.length || acknowledged !== panels.length) return;
  const start = panels.length - chain.ids.length;
  if (start < 0 || !chain.ids.every((id,i) => panels[start+i].data.id === id)) return;
  const anchor = panels[start].data, latest = panels.at(-1);
  const text = anchor.content[0].text, end = text.indexOf('\n');
  if (anchor.source.summary !== 'Full KZ panel' || end < 0 ||
      !text.startsWith('Current KZ panel.') || !chain.current) return;
  const full = text.slice(0,end+1) + chain.current; // includes the fork's archive scope
  const marker = '[KZ state superseded]';
  const archived = {kind:'kz-archived-panel',form:'notice',summary:'Superseded KZ state'};
  // Flow always reissues a complete snapshot from controller state. A consumed
  // panel can be retired before DSH estimates pressure. If a step is cancelled,
  // the missing chain forces a fresh anchor on the next attempt.
  if (entry.solverFlow && chain.ids.length===1 && text===full && entry.lastEvidencePanel) {
    let savedChars=0;
    for (const {seq,data} of panels) {
      savedChars+=data.content[0].text.length-marker.length;
      session.append('user/message',{...data,source:archived,content:[{type:'text',text:marker}]},
        {sourceEventSeqs:[seq],surfaceOp:{op:'replace',startSeq:seq,endSeq:seq}});
    }
    return {retired:panels.length,savedChars};
  }
  if (panels.length<2) return;
  const saved = panels.reduce((n,e) => n+e.data.content[0].text.length,0)
    - full.length - (panels.length-1)*marker.length;
  if (saved <= 0) return;
  const replace = ({seq,data},source,body) => session.append('user/message',
    {...data,source,content:[{type:'text',text:body}]},
    {sourceEventSeqs:[seq],surfaceOp:{op:'replace',startSeq:seq,endSeq:seq}});
  // Install the replacement first so an interrupted fold never loses state.
  if (chain.ids.length > 1) replace(latest,anchor.source,full);
  else if (text !== full) return;
  entry.panelChain = {current:chain.current,ids:[latest.data.id]};
  for (const event of panels.slice(0,-1)) replace(event,archived,marker);
  return {retired:panels.length-1,savedChars:saved};
}

export function panelMessage(entry, current, makeMessage, forceFull = false) {
  const chain = entry.panelChain;
  const visible = !forceFull && panelChainVisible(entry.agent.session, chain?.ids);
  if (visible && chain.current === current) return null;
  // One anchor and up to five deltas. A missing message anywhere in the chain
  // makes every subsequent patch dependent on an unavailable base.
  const previous = !entry.solverFlow && visible && chain.ids.length <= 5 ? chain.current : null;
  const update = encodePanelUpdate(previous, current);
  const delta = update.kind === 'delta';
  const label = delta
    ? 'KZ panel update. Replace the named sections of the previous KZ panel, remove listed sections, and retain the rest.'+
      update.instructions+' Evidence and role claims are fallible.\n'
    : 'Current KZ panel. It supersedes previous KZ panels. Evidence and role claims are fallible.\n';
  const message = makeMessage({content:[{type:'text', text:label+update.text}],
    source:{kind:'kz-state-update',form:'notice',summary:delta?'KZ panel changes':'Full KZ panel'}});
  entry.panelChain = {current, ids:delta ? [...chain.ids, message.id] : [message.id]};
  return message;
}
