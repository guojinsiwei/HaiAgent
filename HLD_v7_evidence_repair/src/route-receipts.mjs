import {digest} from './policy.mjs';

const sha256 = /^[\da-f]{64}$/i;
const tracked = scope => typeof scope === 'string' && scope.startsWith('sha256:') && sha256.test(scope.slice(7));

export function receiptSignature(row) {
  if (!row || row.tool !== 'bash' || !row.executed || !row.complete || row.nativeToolError ||
      row.jobStage || row.arguments?.run_in_background || /^kz-(?:critic|rollback)-/.test(row.callId ?? '') ||
      !Number.isInteger(row.exitCode) || !tracked(row.before) || row.before !== row.after ||
      !sha256.test(row.rawHashes?.stdout ?? '') || !sha256.test(row.rawHashes?.stderr ?? '') ||
      !(row.stdout?.trim() || row.stderr?.trim())) return null;
  return digest([row.before,row.exitCode,row.rawHashes.stdout,row.rawHashes.stderr]);
}

// This is an observed probe family, not a cache identity or evidence that
// the commands are equivalent. A deliberate fresh measurement can run.
export function comparisonFamily(args) {
  if (!args || typeof args.command !== 'string' || args.run_in_background) return null;
  const {command,description,...options} = args;
  // Preserve slice width; repeated empty scans of successive offsets are
  // a useful occasion to inspect a different property of the same data.
  let normalized = command.replace(/\[(\d{1,8}):(\d{1,8})\]/g, (match, start, end) =>
    Number(end) > Number(start) ? '[offset:offset+'+(Number(end)-Number(start))+']' : match);
  // Generated temporary paths may change serial each time. Only mask a serial
  // when that very path is written in this command (an input number can matter).
  const created = [...command.matchAll(/(?:>{1,2}\s*|-o\s+)(\/tmp\/[\w.-]*?[A-Za-z_-])(\d+)(?=[.\s;]|$)/g)];
  // A generated executable may write its last argument and immediately
  // inspect it. Preserve other changing inputs, such as numbered datasets.
  const sideOutput=command.match(/&&\s+(\/tmp\/[\w.-]+)\s+[^\n;&|]*?\s+(\/tmp\/[\w.-]*?[A-Za-z_-])(\d+)(\.[\w-]+)\s+&&\s+(?:od|wc|head|tail)\b[^\n;&|]*?\s+\2\3\4(?:\s|$)/);
  if(sideOutput && created.some(([,stem,n])=>stem+n===sideOutput[1] && n===sideOutput[3]))
    created.push([null,sideOutput[2],sideOutput[3]]);
  for (const [,stem,serial] of created) {
    const prefix = (stem+serial).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    normalized = normalized.replace(new RegExp(prefix+'(?=[.\\s;]|$)','g'),stem+'@serial');
  }
  return digest([normalized,options]);
}

export function advanceReceiptWindow(prior,row,obligation=null) {
  const key=receiptSignature(row);
  if (!key || !row.id) return null;
  const family=comparisonFamily(row.arguments), same=prior?.key===key && obligation===prior.obligation;
  return {key,obligation,scope:row.after,count:same?prior.count+1:1,ids:[...(same?prior.ids:[]),row.id].slice(-12),
    family,family_count:same&&family&&family===prior.family?prior.family_count+1:1};
}
