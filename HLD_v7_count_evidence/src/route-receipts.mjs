import {digest} from './policy.mjs';

const sha256 = /^[\da-f]{64}$/i;
const tracked = scope => typeof scope === 'string' && scope.startsWith('sha256:') && sha256.test(scope.slice(7));

function hasForegroundOutput(row) {
  if (!row || row.tool !== 'bash' || !row.executed || !row.complete || row.nativeToolError ||
      row.jobStage || row.arguments?.run_in_background || /^kz-(?:critic|rollback)-/.test(row.callId ?? '') ||
      !Number.isInteger(row.exitCode) ||
      !sha256.test(row.rawHashes?.stdout ?? '') || !sha256.test(row.rawHashes?.stderr ?? '') ||
      !(row.stdout?.trim() || row.stderr?.trim())) return false;
  return true;
}

export function receiptSignature(row) {
  if (!hasForegroundOutput(row) || !tracked(row.before) || row.before !== row.after) return null;
  return digest([row.before,row.exitCode,row.rawHashes.stdout,row.rawHashes.stderr]);
}

// A partial tree cannot establish action equivalence or support cache reuse.
// Use exact invocation bytes and the observed files to recognize a series of
// equal measurements. A different command or a deliberate fresh sample can run.
function exactShellInvocation(args) {
  if (!args || typeof args.command !== 'string' || args.run_in_background) return null;
  const {description,...invocation}=args;
  return digest(invocation);
}

// A single quoted heredoc creates and invokes one fresh scratch script.
// Retain its body, interpreter, working directory and tool options literally.
export function temporaryPythonProbe(args) {
  if (!args || typeof args.command!=='string' || args.run_in_background) return null;
  const {command,description,...options}=args;
  const match=/^((?:cd [./\w-]+\s*&&\s*)?)cat\s+>\s*(\/tmp\/[\w-]+\.py)\s+<<'([\w]+)'[ \t]*\n([\s\S]+?)\n\3\npython3 \2[ \t]*$/u.exec(command);
  if(!match || match[4].split('\n').includes(match[3]))return null;
  return {key:digest(['temporary_python',match[1],match[4],options]),product:match[2],body:match[4]};
}

function observedInvocation(args,files) {
  const probe=temporaryPythonProbe(args);
  if(probe && !/\b(?:import|class|with|try|raise|yield|async|global|lambda)\b|__|[)\]]\s*\(/u.test(probe.body)) {
    // Restrict the renamed family to numerical/text probes of fingerprinted
    // public inputs. Other scripts still use their exact invocation.
    const inputs=[...probe.body.matchAll(/\bopen\((['"])(\/app\/[\w./-]+)\1\s*,\s*(['"])r[b]?\3\)\.read\(\)/gu)];
    const functions=new Set([...probe.body.matchAll(/^def ([a-zA-Z]\w*)\(/gmu)].map(m=>m[1]));
    const calls=[...probe.body.matchAll(/\b(\w+)\s*\(/gu)].map(m=>m[1]);
    if(inputs.length && inputs.length===calls.filter(c=>c==='open').length &&
      inputs.every(m=>Object.hasOwn(files??{},m[2].slice(5))) &&
      calls.every(c=>functions.has(c)||/^(?:open|read|print|index|split|int|float|str|list|map|range|round|len|sum|min|max|abs|enumerate|in|if|for)$/u.test(c)))
      return probe.key;
  }
  return exactShellInvocation(args);
}

export function observedFilesKey(files) {
  const versions=Object.values(files??{});
  return versions.length && versions.every(v=>typeof v==='string' && /^file:[\da-f]{64}$/u.test(v)) ? digest(files) : null;
}

export function matchesReceiptFamily(run,args,files) {
  return run.observedFiles ? run.observedFiles===observedFilesKey(files) && run.family===observedInvocation(args,files)
    : run.family===comparisonFamily(args);
}

// Recognize a clean staging directory under /tmp. Only its creation, copy
// destinations and entry are renamed. Inputs, quoted payloads and the actual
// measurement after cd keep their spelling in the family key.
function scratchDirectoryFamily(command) {
  const enterTmp=/^\s*cd[ \t]+(["']?)\/tmp\/?\1[ \t]*&&/u;
  if(!enterTmp.test(command))return command;
  const stages=command.split('&&');
  const reset=/^([ \t]*rm[ \t]+-(?:rf|fr)[ \t]+(?:--[ \t]+)?)(["']?)([A-Za-z_][\w.-]*?)(\d+)\2([ \t]*)$/u.exec(stages[1]);
  if(!reset)return command;
  const [,prefix,quote,stem,serial,space]=reset;
  const root=stem+serial, normalizedRoot=stem+'@serial';
  stages[1]=prefix+quote+normalizedRoot+quote+space;
  // Accept whole literal path operands only. Do not interpret embedded shell
  // syntax, directory traversal, or a matching number inside a file name.
  const literal=word=>word.replace(/^(["'])([^"']*)\1$/u,'$2');
  const inside=word=>{
    const name=literal(word);
    return (name===root || name.startsWith(root+'/')) &&
      /^[-\w./]+$/u.test(name) && !name.split('/').includes('..');
  };
  let created=false;
  for(let i=2;i<stages.length-1;i++) {
    const stage=stages[i], words=stage.trim().split(/[ \t]+/u);
    if(/[\r\n]/u.test(stage))return command;
    let firstPath;
    if(words[0]==='mkdir') {
      firstPath=words[1]==='-p'?2:1;
      if(!words[firstPath] || !words.slice(firstPath).every(inside))return command;
      created=true;
    } else if(created && words[0]==='cp' && words.length===3 &&
        /^(?!-)[-\w./*?]+$/u.test(literal(words[1])) && inside(words[2])) {
      firstPath=2;
    } else if(created && words[0]==='cd' && words.length===2 && literal(words[1])===root) {
      stages[i]=stage.replace(root,normalizedRoot);
      return stages.join('&&');
    } else return command;
    let index=0;
    stages[i]=stage.replace(/[^ \t]+/gu,word=>index++<firstPath?word:word.replace(root,normalizedRoot));
  }
  return command;
}

// This is an observed probe family, not a cache identity or evidence that
// the commands are equivalent. A deliberate fresh measurement can run.
export function comparisonFamily(args) {
  if (!args || typeof args.command !== 'string' || args.run_in_background) return null;
  const {command,description,...options} = args;
  // Preserve slice width; repeated empty scans of successive offsets are
  // a useful occasion to inspect a different property of the same data.
  const scratch = scratchDirectoryFamily(command);
  let normalized = scratch.replace(/\[(\d{1,8}):(\d{1,8})\]/g, (match, start, end) =>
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
  return digest(scratch===command?[normalized,options]:['scratch_directory',normalized,options]);
}

export function advanceReceiptWindow(prior,row,obligation=null) {
  let key=receiptSignature(row), observedFiles=null, family;
  if (!key && row?.before==='unknown:incomplete_workspace_observation' && row.after===row.before &&
      hasForegroundOutput(row) && row.exitCode===0 && !row.failureObserved && !row.goalProofs?.length && row.checkStatus!=='public_check_passed') {
    observedFiles=observedFilesKey(row.dependenciesAfter);
    family=observedInvocation(row.arguments,row.dependenciesAfter);
    if (observedFiles && family && observedFiles===observedFilesKey(row.dependenciesBefore))
      key=digest(['partial_observation',family,observedFiles,row.rawHashes.stdout,row.rawHashes.stderr]);
  }
  if (!key || !row.id) return null;
  family??=comparisonFamily(row.arguments);
  const same=prior?.key===key && obligation===prior.obligation;
  return {key,obligation,scope:row.after,count:same?prior.count+1:1,ids:[...(same?prior.ids:[]),row.id].slice(-12),
    family,family_count:same&&family&&family===prior.family?prior.family_count+1:1,...(observedFiles?{observedFiles}:{})};
}
