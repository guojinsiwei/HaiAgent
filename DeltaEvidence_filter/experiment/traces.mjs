import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {classify} from '../src/vendor/terminal.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));
const manifestURL = new URL('./trace-manifest.json', import.meta.url);
const native = new Set(['bash', 'glob', 'grep', 'read', 'edit', 'write']);
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

function identity(tool,args) {
  // Descriptions are UI text. All other native invocation arguments, including
  // path, timeout and ranges, enter the equality key with sorted object keys.
  const canonical = item => item && typeof item === 'object' ?
    (Array.isArray(item) ? item.map(canonical) :
      Object.fromEntries(Object.keys(item).sort().map(key => [key,canonical(item[key])]))) : item;
  const {description,...execution} = args ?? {};
  return {sourceKey:sha256(JSON.stringify([tool,canonical(execution)])),
    category:tool === 'bash' ? classify(args?.command ?? '') :
      ({glob:'listing',grep:'search',read:'read'}[tool] ?? 'generic')};
}

// Raw DSH emits step boundaries. The older transcript export retained original
// line numbers but stripped status rows. Adjacent call/result rows in one model
// step stay together; a gap or fresh assistant text starts a new group.
function groups(bytes, transcript) {
  const batches = [];
  let current = [], previous = 0;
  function finish() {
    if (current.length) batches.push(current);
    current = [];
  }
  for (const raw of bytes.toString('utf8').split(/\r?\n/u)) {
    if (!raw.trim()) continue;
    let json = raw;
    if (transcript) {
      const prefix = /^LINE (\d+) /u.exec(raw);
      if (!prefix) throw new Error('Unnumbered transcript event');
      const line = Number(prefix[1]);
      if (line <= previous) throw new Error('Unordered transcript');
      if (line !== previous + 1) finish();
      previous = line;
      json = raw.slice(prefix[0].length);
    }
    const event = JSON.parse(json);
    if (event.type === 'status' && event.phase === 'step_start') finish();
    else if (event.type === 'text' && current.some(e => e.type === 'tool_result')) finish();
    if (['tool_call','tool_result','text','final','error'].includes(event.type)) current.push(event);
  }
  finish();
  return batches;
}

// Ignore advisory descriptions, planner declarations, receipt references and
// verifier calls. Data is compared only in memory and is never executed.
function argumentText(tool, args) {
  const fields = {
    bash:['command'], glob:['pattern','path'], grep:['pattern','path','include'],
    read:['file_path','offset','limit'], edit:['file_path','old_string','new_string'],
    write:['file_path','content']
  };
  return fields[tool].map(key => args?.[key]).filter(v => ['string','number'].includes(typeof v)).join('\n');
}

function unpack(call, result) {
  if (result?.status !== 'completed' || typeof result.result !== 'string') return null;
  let tool = call.tool, args = call.input, rendered = result.result;
  if (tool === 'kz_strategy') {
    if (args?.execute !== true || !native.has(args.tool)) return null;
    let wrapper;
    try { wrapper = JSON.parse(rendered); } catch { return null; }
    const receipt = wrapper.execution?.receipt;
    if (wrapper.accepted !== true || !receipt || receipt.isError !== false) return null;
    tool = args.tool;
    args = args.arguments;
    if (tool === 'bash') {
      const value = receipt.value;
      if (value?.kind !== 'foreground' || typeof value.stdout?.text !== 'string' ||
          typeof value.stderr?.text !== 'string') return null;
      return {tool, args, stdout:value.stdout.text, stderr:value.stderr.text,
        complete:value.stdout.truncated || value.stderr.truncated ? false :
          (value.stdout.truncated === false && value.stderr.truncated === false ? true : null),
        exitCode:Number.isInteger(value.exitCode) ? value.exitCode : null};
    }
    rendered = (receipt.content ?? []).filter(x => x.type === 'text').map(x => x.text).join('\n');
  }
  if (!native.has(tool)) return null;
  if (tool === 'read') {
    const body = /^<path>[^\n]*<\/path>\s*<type>[^\n]*<\/type>\s*<content>\r?\n([\s\S]*)<\/content>\s*$/u.exec(rendered);
    if (body) rendered = body[1].replace(/\r?\n\((?:End of file|Showing lines)[^\n]*\)\s*$/u, '')
      .replace(/^\d+: /gmu, '');
  }
  let stderr = '', exitCode = null;
  if (tool === 'bash') {
    // These plain DSH records only expose an exit code when explicitly printed.
    const trailer = /(?:^|\n)\[exit code: (-?\d+)\]\s*$/u.exec(rendered);
    if (trailer) {
      exitCode = Number(trailer[1]);
      rendered = rendered.slice(0,trailer.index);
    }
    const marker = /(?:^|\n)\[stderr\](?:\r?\n|$)/u.exec(rendered);
    if (marker) {
      stderr = rendered.slice(marker.index + marker[0].length);
      rendered = rendered.slice(0,marker.index);
    }
  }
  return {tool, args, stdout:rendered, stderr, exitCode};
}

export function decodeTrace(bytes, transcript = false) {
  const batches = groups(bytes, transcript);
  let serial = 0, incompleteBatches = 0, mixedBatches = 0;
  const normalized = batches.map(batch => {
    const calls = batch.filter(e => e.type === 'tool_call');
    const results = new Map(batch.filter(e => e.type === 'tool_result').map(e => [e.callId,e]));
    const actions = [];
    for (const call of calls) {
      const unpacked = unpack(call,results.get(call.callId));
      if (!unpacked) continue;
      const {args,...receipt} = unpacked;
      actions.push({receipt:{...receipt,...identity(receipt.tool,args),id:'E' + ++serial},
        args:argumentText(receipt.tool,args)});
    }
    if (results.size !== calls.length) incompleteBatches++;
    if (calls.length > actions.length && actions.length) mixedBatches++;
    return {actions, complete:actions.length > 0 && actions.length === calls.length &&
      results.size === calls.length && new Set(calls.map(e => e.callId)).size === calls.length};
  });
  const steps = [];
  for (const [index,batch] of normalized.entries()) {
    if (!batch.actions.length) continue;
    const next = normalized[index+1];
    // No future lookup beyond the immediately following recorded model step.
    // Mixed/control steps still expose their genuine receipts to the filter;
    // their next-action metric is unlabelled.
    steps.push({receipts:batch.actions.map(a => a.receipt),
      inputText:batch.actions.map(a => a.args).join('\n'),
      nextText:batch.complete && next?.complete ? next.actions.map(a => a.args).join('\n') : ''});
  }
  return {steps, quality:{batches:batches.length,incompleteBatches,mixedBatches,
    receiptBatches:steps.length,labelledBatches:steps.filter(s => s.nextText).length}};
}

export async function loadTraces({benchmark} = {}) {
  const manifest = JSON.parse(await readFile(manifestURL,'utf8'));
  const selected = manifest.filter(record => !benchmark || record.benchmark === benchmark);
  if (!selected.length) throw new Error('No selected trace records');
  const runs = [], provenance = [];
  for (const record of selected) {
    const bytes = await readFile(path.join(root,record.path));
    if (bytes.length !== record.bytes || sha256(bytes) !== record.archiveSha256)
      throw new Error('Historical trace has changed: ' + record.path);
    const {steps,quality} = decodeTrace(bytes,record.path.endsWith('transcript.txt'));
    runs.push({...record,steps,quality});
    provenance.push({...record,quality});
  }
  return {runs,provenance};
}
