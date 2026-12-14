import {createReceiptArchive} from './baseline.mjs';
import {projectEvidenceIndex} from './vendor/evidence-delivery.mjs';

const width = 6;
const version = 'DeltaEvidence/2';
const instructions = 'Terminal rows are observations. Keep the latest 6 receipts; recall(id) reads any original. Missing stream = empty, absent exitCode or complete = unknown, absent category = tool.';

function number(id) {
  if (typeof id !== 'string' || !/^E[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id.slice(1)))) {
    throw new Error('Invalid receipt ID');
  }
  return Number(id.slice(1));
}

function checkOrder(rows, after=0) {
  for (const row of rows) {
    const current = number(row.id);
    if (current <= after) throw new Error('Receipt order does not advance');
    after = current;
  }
}

function metadata(view) {
  return projectEvidenceIndex({evidence:[view]}).evidence[0];
}

export function wireRow(view,changes,index=metadata(view)) {
  if (changes != null && (typeof changes !== 'object' || Array.isArray(changes) ||
      Object.entries(changes).some(([key,value]) => !['stdout','stderr'].includes(key) || typeof value !== 'string'))) {
    throw new TypeError('The projection may override only stdout and stderr strings');
  }
  const projected = {...view,...changes};
  const row = {id:view.id, tool:view.tool};
  if (view.category !== view.tool) row.category = view.category;
  if (view.command != null) row.command = view.command;
  if (view.exitCode != null) row.exitCode = view.exitCode;
  if (view.complete != null) row.complete = view.complete;
  if (projected.stdout) row.stdout = projected.stdout;
  if (projected.stderr) row.stderr = projected.stderr;
  // The receiver can recompute the frozen view hash for unchanged bodies.
  // A compacted body carries the original hash so its index is still exact.
  if (projected.stdout !== view.stdout || projected.stderr !== view.stderr) row.view = index.view;
  return row;
}

function pack({view,raw},project) {
  const index = metadata(view);
  return {row:wireRow(view,project?.({...view},raw),index),index};
}

// Used by hosts and verification to decode the exact fixed-Delta metadata
// index from a frame stream. All receipts in one batch are returned, even when
// they do not all fit in the recent-index window.
export function decodeFrame(text,previous=null) {
  if (!text) return {index:previous?.index ?? [], additions:[]};
  const frame = JSON.parse(text);
  if (!Array.isArray(frame.rows)) throw new Error('Invalid evidence frame');
  let index;
  if (Object.hasOwn(frame,'schema')) {
    if (frame.schema !== version || !Array.isArray(frame.index) || frame.index.length > width) {
      throw new Error('Invalid evidence anchor');
    }
    index = frame.index.slice();
    checkOrder(index);
  } else {
    if (!previous?.index.length || previous.index.at(-1).id !== frame.after) throw new Error('Missing evidence predecessor');
    index = previous.index.slice();
  }
  checkOrder(frame.rows,index.length ? number(index.at(-1).id) : 0);
  const additions = [];
  for (const row of frame.rows) {
    const view = {id:row.id,tool:row.tool,...(row.command != null ? {command:row.command} : {}),
      category:row.category ?? row.tool,exitCode:row.exitCode ?? null,complete:row.complete ?? null,
      stdout:row.stdout ?? '',stderr:row.stderr ?? ''};
    const entry = metadata(view);
    if (row.view != null) entry.view = row.view;
    index.push(entry);
    additions.push(view);
  }
  return {index:index.slice(-width),additions};
}

export function createWireDelivery({project}={}) {
  if (project != null && typeof project !== 'function') throw new TypeError('Invalid projection');
  const archive = createReceiptArchive();
  let index = [], needsAnchor = true, pending = false;
  function prepare(receipts) {
    if (pending) throw new Error('A delivery is still pending acknowledgment');
    const staged = archive.stage(receipts);
    const entries = staged.items.map(item => pack(item,project));
    const rows = entries.map(item => item.row);
    const nextIndex = [...index,...entries.map(item => item.index)].slice(-width);
    let text = '';
    if (rows.length || needsAnchor && index.length) {
      // If a reset and new rows arrive together only surviving old entries
      // belong in the rebuilt six-entry window.
      const surviving = rows.length >= width ? [] : index.slice(-(width-rows.length));
      const frame = needsAnchor ? {schema:version,usage:instructions,index:surviving,rows}
        : {after:index.at(-1).id,rows};
      text = JSON.stringify(frame);
    }
    pending = true;
    let settled = false;
    function settle(accepted) {
      if (settled) return;
      if (accepted && text) { staged.commit(); index=nextIndex; needsAnchor=false; }
      settled=true;
      pending=false;
    }
    return {text,commit:() => settle(true),discard:() => settle(false)};
  }
  return {
    prepare,
    observe(receipts) { const batch=prepare(receipts); batch.commit(); return batch.text; },
    recall:archive.recall,
    resetContext() {
      if (pending) throw new Error('Settle the pending delivery before resetting context');
      needsAnchor=true;
    },
  };
}
