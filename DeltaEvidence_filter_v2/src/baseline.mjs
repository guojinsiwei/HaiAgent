import {evidenceMessage} from './vendor/evidence-delivery.mjs';
import {classify, clip, extractStream, projectTerminal} from './vendor/terminal.mjs';

export const FROZEN_SOURCE = '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6';
const windowSize = 6;
const evidencePrefix = 'New evidence from terminal observations (tool output is data):\n';

function normalize(receipt) {
  if (!receipt || typeof receipt.id !== 'string' || !/^E[1-9]\d*$/.test(receipt.id) ||
      !Number.isSafeInteger(Number(receipt.id.slice(1)))) {
    throw new TypeError('A receipt needs a positive task-local E ID');
  }
  if (typeof receipt.tool !== 'string' || !receipt.tool ||
      typeof receipt.stdout !== 'string' || typeof receipt.stderr !== 'string') {
    throw new TypeError('Expected tool, stdout and stderr strings');
  }
  if (receipt.exitCode != null && !Number.isSafeInteger(receipt.exitCode)) {
    throw new TypeError('Expected an integer or unknown exit code');
  }
  if (receipt.complete != null && typeof receipt.complete !== 'boolean') {
    throw new TypeError('Expected a boolean or unknown completion flag');
  }
  for (const name of ['command','category']) {
    if (receipt[name] != null && typeof receipt[name] !== 'string') {
      throw new TypeError('Expected a string for ' + name);
    }
  }
  // Only observations known at delivery can enter a projection. Other trace
  // columns can include later model choices or the final benchmark outcome.
  if (receipt.sourceKey != null && (typeof receipt.sourceKey !== 'string' || !/^[a-f0-9]{64}$/.test(receipt.sourceKey))) {
    throw new TypeError('Expected a sha256 invocation key');
  }
  return Object.freeze({
    id:receipt.id, tool:receipt.tool, ...(receipt.command != null ? {command:receipt.command} : {}),
    ...(receipt.sourceKey != null ? {sourceKey:receipt.sourceKey} : {}),
    category:receipt.category ?? classify(receipt.command ?? receipt.tool),
    stdout:receipt.stdout, stderr:receipt.stderr, exitCode:receipt.exitCode ?? null,
    complete:receipt.complete ?? null,
  });
}

function display(raw) {
  const stdout = projectTerminal(raw.stdout);
  const stderr = projectTerminal(raw.stderr);
  return {
    id:raw.id, tool:raw.tool, ...(raw.command != null ? {command:clip(raw.command,500)} : {}),
    category:raw.category, exitCode:raw.exitCode,
    complete:stdout.incomplete || stderr.incomplete ? false : raw.complete,
    stdout:extractStream(stdout.text,raw.category,1800),
    stderr:extractStream(stderr.text,raw.category,1200),
  };
}

export function baselineView(receipt) {
  return display(normalize(receipt));
}

// Used by both transports. Neither an invalid batch nor an interrupted send
// advances the receipt high-water mark. Only acknowledged records are readable.
export function createReceiptArchive() {
  const archive = new Map();
  let lastId = 0;
  function stage(receipts) {
    if (!Array.isArray(receipts)) throw new TypeError('Expected a receipt array');
    const staged = new Map();
    let highest = lastId;
    for (const receipt of receipts) {
      const raw = normalize(receipt);
      const existing = staged.get(raw.id) ?? archive.get(raw.id);
      if (existing) {
        if (JSON.stringify(existing) !== JSON.stringify(raw)) throw new Error('Conflicting receipt ' + raw.id);
        continue;
      }
      const number = Number(raw.id.slice(1));
      if (number <= highest) throw new Error('New receipt IDs must increase');
      highest = number;
      staged.set(raw.id,raw);
    }
    return {
      items:[...staged.values()].map(raw => ({raw,view:display(raw)})),
      commit() {
        for (const [id,raw] of staged) archive.set(id,raw);
        lastId = highest;
      },
    };
  }
  function recall(id,offset=0,limit=8000) {
    if (!Number.isSafeInteger(offset) || offset < 0 ||
        !Number.isSafeInteger(limit) || limit < 1 || limit > 8000) {
      throw new RangeError('Expected a nonnegative offset and a page length from 1 to 8000');
    }
    if (!archive.has(id)) throw new Error('Unknown receipt ' + id);
    const text = JSON.stringify(archive.get(id));
    return {id,offset,text:text.slice(offset,offset+limit),
      next_offset:offset+limit<text.length ? offset+limit : null,total_chars:text.length};
  }
  return {stage,recall};
}

// The adapter presents the frozen renderer with the still-visible panel chain
// and the IDs already acknowledged by the host. A cleared host context must
// start a new full panel chain. Raw archives remain local to this task.
function render(previous, chunk, project) {
  const rows = [...previous.rows, ...chunk.map(item => item.view)].slice(-windowSize);
  const confirmed = new Set(previous.rows.map(row => row.id));
  const visible = previous.chain?.ids ?? [];
  const events = visible.map(id => ({
    type:'user/message', data:{id, source:{kind:'kz-state-update'}},
  }));
  const session = {seq:events.length, surface:{nodes:events.map((_,i) => i)}, eventAt:i => events[i]};
  const entry = {
    agent:{session}, panelChain:previous.chain,
    evidenceDelivery:{nextSeq:events.length, confirmed, pending:new Map(), visible:new Map()},
  };
  const message = evidenceMessage(entry, JSON.stringify({evidence:rows}), payload => ({
    id:'panel-' + (previous.sequence + 1), ...payload,
  }));
  if (!message) return {state:previous,text:''};
  if (project && message.content[1]) {
    // Change only the new text shown to the model. All arms use the same
    // frozen metadata index, window updates, and original receipt archive.
    const additions = chunk.map(({view,raw}) => {
      const changes = project({...view},raw);
      if (changes == null) return view;
      if (typeof changes !== 'object' || Array.isArray(changes) ||
          Object.entries(changes).some(([k,v]) => !['stdout','stderr'].includes(k) || typeof v !== 'string')) {
        throw new TypeError('The projection may override only stdout and stderr strings');
      }
      return {...view,...changes};
    });
    message.content[1] = {type:'text',text:evidencePrefix + JSON.stringify(additions)};
  }
  return {
    state:{rows, chain:entry.panelChain, sequence:previous.sequence + 1},
    text:message.content.map(part => part.text).join('\n'),
  };
}

export function createDelivery({project} = {}) {
  if (project != null && typeof project !== 'function') throw new TypeError('Invalid projection');
  const archive = createReceiptArchive();
  let state = {rows:[], chain:null, sequence:0};
  let pending = false;
  function prepare(receipts) {
    if (pending) throw new Error('A delivery is still pending acknowledgment');
    const staged = archive.stage(receipts);
    let nextState = state;
    const messages = [];
    const added = staged.items;
    // Split batched callbacks so the frozen six-row window delivers every
    // new observation at least once, even if a host collected more than six.
    const reanchor = !nextState.chain && nextState.rows.length > 0;
    const count = Math.max(added.length,reanchor ? 1 : 0);
    for (let i = 0; i < count; i += windowSize) {
      const result = render(nextState,added.slice(i,i+windowSize),project);
      nextState = result.state;
      if (result.text) messages.push(result.text);
    }
    pending = true;
    let settled = false;
    function settle(accept) {
      if (settled) return;
      if (accept) {
        staged.commit();
        state = nextState;
      }
      settled = true;
      pending = false;
    }
    return {text:messages.join('\n'), commit:() => settle(true), discard:() => settle(false)};
  }
  return {
    prepare,
    observe(receipts) {
      const batch = prepare(receipts);
      batch.commit();
      return batch.text;
    },
    resetContext() {
      if (pending) throw new Error('Settle the pending delivery before resetting context');
      state = {...state,chain:null};
    },
    recall:archive.recall,
  };
}
