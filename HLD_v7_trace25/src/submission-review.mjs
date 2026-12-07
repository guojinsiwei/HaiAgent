import {posix} from 'node:path';
import {commandIdentity, digest} from './policy.mjs';
import {deliveryPaths} from './progress.mjs';
import {artifactTarget} from './artifacts.mjs';
import {relativeTarget} from './memory.mjs';
import {verificationKey} from './verification-identity.mjs';
import {ambiguousPresenceMarker,reviewInstructionLines} from './public-contract.mjs';

const regexLiteral=text=>text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');

// Resolve ordinary sentence punctuation and explicit multi-line output lists
// only after the Solver submits. Use V7's existing path and root checks.
const negation=/\b(?:not(?! only\b)|never|without|avoid|exclude[ds]?|excluding|except|forbidden|prohibited|omit|no|don't|mustn't)\b|禁止|不要|不得|无需/iu;
function affirmativeText(text) {
  // A format qualifier can sit between the value and its destination. Remove
  // just that modifier; keep all prohibitions on actions and paths intact.
  text=text.replace(/\bwithout\s+(?:spaces?|commas?|whitespace|quotes?|newlines?)(?:\s*(?:,|and\b|or\b)\s*(?:spaces?|commas?|whitespace|quotes?|newlines?))*(?:\s*\(e\.g\.\s*["'\d., +-]+\))?\s+(?=(?:to|into|in)\s+(?:the\s+)?(?:file\b|[./]))/giu,' ');
  const clauses=text.split(/(?<=[.!?。！？])\s+|[;；]|,?\s+\b(?:but|instead)\s+|,?\s+\band\s+(?=(?:do\b|never\b|create\b|write\b|save\b|produce\b|generate\b))/iu);
  return clauses.map(clause=>{
    const at=clause.search(negation);
    if(at<0)return clause;
    // Preserve an affirmative action before a subordinate prohibition. A noun
    // preceding "must not exist" is not itself an affirmative action.
    const prefix=clause.slice(0,at);
    return /\b(?:generate|create|produce|write|save|deliver)\b|生成|创建|保存|交付/iu.test(prefix)?prefix:'';
  }).filter(Boolean).join('\n');
}
export function submissionPaths(task,root) {
  const lines=[],listedPaths=new Set();
  let outputList=false,excludedList=false;
  for(const line of reviewInstructionLines(task,{listedPaths})) {
    const item=/^\s*(?:[-*+]|\d+[.)])\s/.test(line);
    if(line.trim() && !item){outputList=false;excludedList=false;}
    const positive=affirmativeText(line);
    if(!positive && negation.test(line) && /[:：]\s*$/.test(line)) {
      excludedList=true;
      lines.push('#'); // end an earlier "Required outputs" section
    }
    if(excludedList)continue;
    const named=positive.match(/^(?:please\s+)?(?:write|create|deliver|produce)\s+(?:me\s+)?(?:a\s+single|one)\s+(?:source\s+)?file\s+(?:in|at|named|called)\s+[`"']?((?:[./\w-]+\/)?[\w-]+(?:\.[\w-]+)+)(?=[`"',\s.:;]|$)/iu);
    if(named)listedPaths.add(named[1]);
    if(positive)lines.push((outputList?'Save ':'')+positive.replace(/\.(?=\s|$)/g,''));
    if(/\b(?:write|save|output|produce)\b.*\b(?:files?|paths?|as|to)\s*:\s*$/i.test(positive))outputList=true;
  }
  const paths=new Set(deliveryPaths(lines.join('\n'),root));
  for(const raw of listedPaths) {
    try {
      const key=root?artifactTarget(root,raw):relativeTarget(raw.replace(/^\/app\//u,''));
      if(!/^(?:tests|solution|logs\/verifier|\.git)\//u.test(key))paths.add(key);
    }catch{} // Explicit lists use the same configured artifact roots.
  }
  return [...paths];
}

// Build examples sometimes name an executable alongside a single source deliverable.
export function exampleBuildOutputs(task,root,requested) {
  if(requested.length!==1 || !/\b(?:single|one)\s+(?:source\s+)?file\b/i.test(task))return [];
  const outputs=new Set();
  for(const [,sample] of task.matchAll(/`([^`\n]+)`/gu)) {
    const [kind,compiler,args]=commandIdentity(sample.split(/\s+&&\s+/u)[0]);
    if(kind!=='literal' || !['cc','gcc','clang','c++','g++','clang++'].includes(compiler))continue;
    const i=args.indexOf('-o');
    if(i<0 || !args[i+1])continue;
    try {
      if(!args.some((arg,index)=>index!==i+1 && !arg.startsWith('-') && artifactTarget(root,arg)===requested[0]))continue;
      const output=artifactTarget(root,args[i+1]);
      if(output!==requested[0] && posix.dirname(output)===posix.dirname(requested[0]))outputs.add(output);
    }catch{/* Only named products inside the configured delivery scope. */}
  }
  return [...outputs];
}

export function newFailureSince(evidence,nextEvidence) {
  const old=new Set(),recent=[];
  for(const row of Object.values(evidence)) {
    if(!row.complete || !row.executed || row.nativeToolError || !Number.isInteger(row.exitCode) || row.exitCode===0)continue;
    const signature=digest([row.command,row.exitCode,row.rawHashes??[row.stdout,row.stderr]]);
    if(Number(row.id.slice(1))<nextEvidence)old.add(signature);
    else recent.push(signature);
  }
  return recent.some(key=>!old.has(key));
}

// Resolve only literal paths. An unknown cwd cannot identify an absolute
// loader error by basename alone.
function checkPath(base, name) {
  const normalized = posix.normalize(name.replaceAll('\\','/'));
  if (/^(?:[a-z]:)?\//i.test(normalized) || !base) return normalized;
  return posix.join(base.replaceAll('\\','/'), normalized);
}

// Parse only to locate a checker. The executed command and its cache identity
// retain all environment settings, wrappers and interpreter options.
function checkerInvocation(command) {
  return commandIdentity(command.trim().replace(/^(?:PYTHONPATH=[\w./:-]+\s+)/u,''));
}

export function checkerEntry(receipt, workspace) {
  const command = receipt.command.command;
  let cwd = checkPath(workspace, receipt.command.workdir || '.');
  let invocation = checkerInvocation(command);
  if (invocation[0]!=='literal') {
    const stages = command.split('&&');
    if (stages.length!==2) return false;
    const [kind,cd,args] = commandIdentity(stages[0]);
    if (kind!=='literal' || cd!=='cd') return false;
    const directory = args.length===2 && args[0]==='--' ? args[1] : args.length===1 ? args[0] : null;
    if (!directory || directory.startsWith('-')) return false;
    cwd = checkPath(cwd,directory);
    invocation = checkerInvocation(stages[1]);
  }
  if (invocation[0]!=='literal') return false;
  let [,interpreter,args] = invocation;
  if (['timeout','/usr/bin/timeout'].includes(interpreter) && /^\d+(?:\.\d+)?[smhd]?$/u.test(args[0])) {
    interpreter=args[1]??'';
    args=args.slice(2);
  }
  const exe = posix.basename(interpreter);
  if (/^python(?:\d+(?:\.\d+)*)?(?:\.exe)?$/i.test(exe)) {
    while (['-u','-B'].includes(args[0])) args=args.slice(1);
  }
  const script = args[0]==='--' ? args[1] : args[0];
  if (!script || script.startsWith('-')) return false;
  if (!/^(?:python(?:\d+(?:\.\d+)*)?|node|bash|sh)(?:\.exe)?$/i.test(exe)) return null;
  return {exe,cwd,path:checkPath(cwd,script)};
}

export function checkerEntryTarget(receipt, workspace) {
  const entry=checkerEntry(receipt,workspace);
  if (!entry || !workspace) return null;
  try {return artifactTarget(workspace,entry.path);} catch {return null;}
}

// Distinguish the missing checker itself from a missing input of that checker.
export function checkerUnavailable(receipt, task, workspace) {
  if (!receipt.observation_complete || !receipt.execution_identity?.exact_command ||
      ['tool_error','not_executed','unknown'].includes(receipt.command_execution)) return true;
  if (receipt.command_execution!=='failed') return false;
  const entry=checkerEntry(receipt,workspace);
  if(!entry)return false;
  const {exe,cwd}=entry, stderr=String(receipt.stderr);
  let missing;
  if (/^python(?:\d+(?:\.\d+)*)?(?:\.exe)?$/i.test(exe)) {
    missing = stderr.match(/^[^\r\n]*?python(?:\d+(?:\.\d+)*)?(?:\.exe)?: can't open file ['"](.+?)['"]: \[Errno 2\] No such file or directory\s*$/im)?.[1];
  } else if (/^node(?:\.exe)?$/i.test(exe) && !/^Require stack:/im.test(stderr)) {
    missing = stderr.match(/^Error: Cannot find module ['"]([^\r\n]+)['"]\s*$/m)?.[1];
  } else if (['sh','bash'].includes(exe)) {
    missing = stderr.trim().match(/^(?:\/(?:usr\/)?bin\/)?(?:bash|sh): ([^\r\n]+): No such file or directory$/u)?.[1];
  }
  if(!missing || checkPath(cwd,missing)!==entry.path)return false;
  const paths=[entry.path,checkerEntryTarget(receipt,workspace)].filter(Boolean);
  return !paths.some(name=>new RegExp('(?<![\\w./-])'+regexLiteral(name)+'(?![\\w/-]|\\.[\\w-])','u').test(task.replaceAll('\\','/')));
}

function usableReceipt(row) {
  return row.check_available && row.evidence_id && row.observation_complete &&
    row.execution_identity?.exact_command && ['succeeded','failed'].includes(row.command_execution);
}

function assertionExpected(row) {
  if(row.command_execution!=='failed')return null;
  const log=row.stdout+'\n'+row.stderr;
  if(!/^(?:\s*E\s+)?\s*AssertionError\b/m.test(log))return null;
  // Node equality errors print a structured expected value; Python emits
  // the failing source line (pytest also prints a rewritten equality).
  const node=/^\s*operator:\s*['"](?:strictEqual|equal|deepStrictEqual)['"]/m.test(log);
  const match=node
    ? log.match(/^\s*expected:\s*(?:'([^'\r\n]+)'|"([^"\r\n]+)"|(-?\d+(?:\.\d+)?|true|false))\s*,?\s*$/m)
    : log.match(/^(?:\s*E\s+)?\s*assert\s+[^\r\n]*?\s*==\s*(?:'([^'\r\n]+)'|"([^"\r\n]+)"|(-?\d+(?:\.\d+)?|True|False))\s*(?:,\s*['"][^\r\n]*['"])?\s*$/m);
  return match && (match[1]??match[2]??match[3]);
}

function publicLiteral(text,value) {
  if(!value || typeof text!=='string')return false;
  // "42" inside a filename, decimal, or another number is not a stated 42.
  return new RegExp('(?<![\\w.])'+regexLiteral(value)+'(?!\\w|\\.\\w)','u').test(text);
}

// Only persist an obligation the harness can check again. A proposed probe's
// exit code and a model-authored pass marker have no inherent task semantics.
export function publicFailure(row, catalog) {
  if (!usableReceipt(row) || row.passed || row.basis?.level!=='attributed_correctness_basis') return null;
  for (const {id,quote} of catalog) {
    if (!row.requirement_quotes?.includes(quote)) continue;
    const rule=row.basis.expected_rule;
    const markers=(row.assertions??[]).filter(a=>a.status==='not_met' && a.text?.trim() &&
      publicLiteral(rule,a.text) && publicLiteral(quote,a.text) && !ambiguousPresenceMarker(quote,a.text)).map(a=>a.text);
    const statedOutput=row.basis.kind==='public_spec' && typeof rule==='string' && quote.includes(rule) &&
      row.command_execution==='succeeded' && markers.length>0;
    // A public test runner can exit nonzero for a missing prerequisite too.
    // Require the named invocation and an actual assertion/test failure.
    const namedTest=row.basis.kind==='provided_test' && quote.includes(row.command.command) &&
      row.command_execution==='failed' && /(?:^|\n)\s*(?:FAILED\b|FAIL:|AssertionError\b)|\b[1-9]\d* (?:tests? failed|failed)\b/m.test(row.stdout+'\n'+row.stderr);
    const expected=assertionExpected(row);
    const failedEquality=row.basis.kind==='public_spec' && publicLiteral(rule,expected) &&
      publicLiteral(quote,expected) && quote.includes(rule) && !ambiguousPresenceMarker(quote,expected);
    if (!statedOutput && !namedTest && !failedEquality) continue;
    const feedback={kind:'failed_public_check',evidence_id:row.evidence_id,requirement_ref:id,
      command:row.command.command,result:(row.stderr||row.stdout||'').slice(-750),assertions:row.assertions};
    return {command:row.command,checker_version:row.checker_version??null,requirement:quote,markers:statedOutput?markers:[],feedback};
  }
  return null;
}

export function reviewConcern(receipts, verdict, catalog) {
  const claim=verdict.counterexample;
  const row=claim && receipts.find(r=>r.evidence_id===claim.evidence_id && usableReceipt(r));
  const requirement=catalog.find(r=>r.id===claim?.requirement_ref);
  if (row && requirement && row.requirement_quotes?.includes(requirement.quote) &&
      ['stdout','stderr'].includes(claim.field) && typeof claim.quote === 'string' &&
      claim.quote.trim() && row[claim.field]?.includes(claim.quote) && typeof claim.reason === 'string' && claim.reason.trim())
    return {kind:'observed_discrepancy', evidence_id:row.evidence_id, requirement_ref:claim.requirement_ref,
      observation:claim.quote.slice(0,350), reason:claim.reason.slice(0,500)};
  return null;
}

// A reviewer may call any unproven claim ambiguous. Surface a choice only
// when a bound, fresh observation actually shows distinct labeled results and
// the review discusses at least two of them.
export function interpretationReview(updates, gaps, receipts, catalog, delivery) {
  if(!Array.isArray(updates) || !gaps.length || !receipts.length)return null;
  const choices=[];
  let allBound=true;
  for(const gap of gaps) {
    const requirement=catalog.find(q=>q.quote===gap.requirement_quote);
    const update=updates.find(u=>u?.gap_id===gap.id && ['open','needs_reverification'].includes(u.status));
    const rows=receipts.filter(r=>usableReceipt(r) && r.passed && !r.reused_current_receipt &&
      r.gap_ids?.includes(gap.id) && r.requirement_quotes?.includes(requirement?.quote) &&
      update?.evidence_ids?.includes(r.evidence_id));
    if(!requirement || gap.proof_obligation!=='correctness_basis' || !rows.length) {
      allBound=false;
      continue;
    }
    const reason=String(update.reason??'');
    if(!/\b(?:ambiguous|ambiguity|disambiguate|interpretations?|whether|scope choice|which fields?)\b/iu.test(reason))continue;
    for(const row of rows) {
      const pairs=row.stdout.split(/\r?\n/).map(line=>
        /^\s*([\w][\w .+/-]{0,55}?)\s*(?:[:=]\s*|\s+)([-+]?\d+(?:\.\d+)?)\s*$/u.exec(line)
      ).filter(Boolean);
      if(pairs.length<2 || pairs.length>8)continue;
      const cited=pairs.filter(([,label,value])=>{
        const name=label.trim().split(/[\s_-]+/u).at(-1);
        const boundValue=new RegExp('(?<![\\p{L}\\d.])'+regexLiteral(name)+
          '\\s*(?:[:=]|is|gives|yields)?\\s*'+regexLiteral(value)+'(?![\\w]|\\.\\d)','iu');
        return boundValue.test(reason);
      });
      if(new Set(cited.map(p=>p[1])).size<2 || new Set(cited.map(p=>Number(p[2]))).size<2)continue;
      choices.push({gap_id:gap.id,requirement_ref:requirement.id,requirement:requirement.quote.slice(0,800),
        critic_assessment:reason.slice(0,800),evidence_id:row.evidence_id,observed_choices:pairs.map(p=>p[0].trim())});
      break;
    }
  }
  if(!choices.length)return null;
  // Only coalesce consecutive *fresh* reviews covering all open obligations
  // with the same commands, public assertions, outputs and submitted bytes.
  const fresh=receipts.every(r=>usableReceipt(r) && r.passed && !r.reused_current_receipt &&
    r.basis?.level==='attributed_correctness_basis');
  const identity=allBound && fresh && delivery ? digest([delivery,
    gaps.map(g=>[g.id,g.obligation_id,g.requirement_quote,g.detail,g.status]),
    choices.map(c=>[c.gap_id,c.observed_choices]),
    receipts.map(r=>[verificationKey(r.command),r.checker_version,r.gap_ids,r.requirement_quotes,r.assertions,
      r.basis?.kind,r.basis?.level,r.basis?.sources,
      r.exitCode,r.stdout,r.stderr])]) : null;
  return {choices,identity};
}

export function reconcileFailures(previous, receipts, catalog) {
  const pending=[...previous];
  for (const row of receipts) {
    if (!usableReceipt(row) || row.reused_current_receipt) continue;
    const sameCheck=issue=>verificationKey(issue.command)===verificationKey(row.command) &&
      row.requirement_quotes?.includes(issue.requirement);
    if (row.passed && row.basis?.level==='attributed_correctness_basis') {
      for (let i=pending.length-1;i>=0;i--) {
        const issue=pending[i];
        if (sameCheck(issue) && issue.checker_version && issue.checker_version===row.checker_version &&
            Number(row.evidence_id.slice(1))>Number(issue.feedback.evidence_id.slice(1)) &&
            issue.markers.every(text=>row.stdout.includes(text))) pending.splice(i,1);
      }
    }
    const failure=publicFailure(row,catalog);
    if (failure) {
      const index=pending.findIndex(issue=>sameCheck(issue) && issue.requirement===failure.requirement &&
        issue.checker_version===failure.checker_version && digest(issue.markers)===digest(failure.markers));
      if (index<0) pending.push(failure);
      else pending[index]=failure;
    }
  }
  return pending;
}

// Compare requested outputs and observations from the previous review's checks.
// For tasks with no known public targets use the ordinary workspace fingerprint.
export function submissionIdentity(state, commands, world) {
  const requested = new Set(state.delivery?.requested_artifacts ?? []);
  for (const name of Object.keys(state.dependencies ?? {})) {
    if ((name.includes('/') && state.taskGoal?.includes(name)) || state.taskGoal?.includes('/'+name) ||
        state.taskGoal?.includes('`'+name+'`')) requested.add(name);
  }
  const targets = [...requested].sort().map(name => [name,state.dependencies?.[name]]);
  const latest = new Map();
  for (const row of Object.values(state.evidence ?? {})) {
    if (commands.includes(row.command) && row.complete && row.executed && !row.nativeToolError)
      latest.set(row.command,[row.exitCode,row.rawHashes ?? [row.stdout,row.stderr]]);
  }
  const fallback = !targets.length || targets.some(([,v])=>!v || v==='unknown');
  if (fallback && !world && !state.scope?.startsWith('sha256:')) return null;
  return digest([targets, fallback ? state.scope : null, world && [world.revision,world.submitted],
    commands.map(command => latest.get(command) ?? null)]);
}
