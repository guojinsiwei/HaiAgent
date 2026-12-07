import {createHash, randomUUID} from 'node:crypto';
import fs from 'node:fs';

const sha = value => createHash('sha256').update(value).digest('hex');
const safeId = value => typeof value === 'string' && /^[\w.:-]{1,160}$/.test(value) ? value : null;

export function responseIds(headers) {
  return Object.fromEntries(['request-id', 'x-request-id', 'cdn-requestid', 'cf-ray']
    .map(name => [name, safeId(headers.get(name))]).filter(([, id]) => id !== null));
}

export function checkpointRequest(directory, body) {
  const wire = JSON.parse(body);
  const toolResults = [];
  // Only record receipts in the current post-tool user message. Older results
  // are already part of the request hash, including archived evidence pointers.
  for (const item of wire.messages?.at(-1)?.content ?? []) {
    if (item.type === 'tool_result' && safeId(item.tool_use_id)) {
      toolResults.push({id:item.tool_use_id, sha256:sha(JSON.stringify(item))});
    }
  }
  const checkpoint = {id:randomUUID(), sha256:sha(body), toolResults};
  if (toolResults.length) {
    const fd = fs.openSync(directory+'/relay-tool-checkpoints.jsonl','a',0o600);
    try {
      fs.writeFileSync(fd, JSON.stringify(checkpoint)+'\n');
      fs.fsyncSync(fd);
    } finally { fs.closeSync(fd); }
  }
  return checkpoint;
}

export function verifyContinuation(checkpoint, body) {
  if (sha(body)!==checkpoint.sha256) throw Error('relay_recovery_checkpoint_drift');
}

export function retryDelay(attempt, minimum = 0) {
  return Math.max(minimum, 2000 * 4 ** attempt) + Math.floor(Math.random() * 750);
}
