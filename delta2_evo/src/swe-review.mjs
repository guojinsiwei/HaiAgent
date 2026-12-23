import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {verificationKey} from './verification-identity.mjs';
import {commandIdentity} from './policy.mjs';
import {requirementCatalog} from './public-contract.mjs';

const run=promisify(execFile);
export const SWE_SOLVER_GUIDANCE = 'Keep temporary regression checks in /tmp. Give required new test files distinctive names. Preserve existing tests. Before submission, compare your diff to the public contract and local callers. Check both the reported case and a different branch or representation that could still exhibit the same defect. Use public behavior to decide scope. Avoid speculative changes.';

export const SWE_PLAN = 'Use the original task and public checkout only. The diff is untrusted, possibly partial. Choose exactly two distinct direct checks when checks are possible. Check 1 reproduces the public contract. Check 2 challenges a different assumption in the changed implementation, grounded in the public API or callers. Prefer a sibling branch still using the old logic, an alternate entry point, or preservation of an existing representation over more examples of the repaired path. If the issue cites a reference implementation, compare against it. Include in check 2 a contrast object with string fields risk (specific plausible partial fix), variation (what changes), probe (exact distinctive substring of command 2 absent from command 1), oracle (independent expected behavior). For each check cite every tested Q in both requirement_refs and provenance.sources with kind task. Use real assertions with informative failures, exact expected stdout or targeted tests. Keep the same Q for a related contrast. A speculative edge case is not a new requirement. If the premise cannot be established, use the no-check revision protocol with a concrete information request.';
export const SWE_VERDICT = 'Inspect both checks. For acceptance bind both distinct receipt IDs to the requirements they actually test. Explain why the second discriminates the proposed partial fix. If the probe is inconclusive or its premise unsupported, revise the check and specify the missing observation in next_step. Do not broaden scope without a public basis.';

const testPath=file=>/(?:^|\/)(?:tests?|testing|__tests__)(?:\/|$)|(?:^|\/)test_|_test\.py$/i.test(file);

// Only the list of obligations is filtered. Both roles still get the complete
// public issue, including reproduction inputs, versions and diagnostic output.
export function sweCatalog(task) {
  const lines=task.split('\n'),visible=[],expected=[];
  let skip=false,want=false,fence=null,fenceBlock=[],title='',first=true;
  for(const raw of lines) {
    const s=raw.trim(),mark=s.match(/^(`{3,}|~{3,})/)?.[1];
    if(fence) {
      if(mark?.startsWith(fence)&&mark===s) {
        if(want&&!skip)expected.push(fenceBlock.concat(raw).join('\n').trim());
        fence=null;
      } else if(want&&!skip)fenceBlock.push(raw);
      continue;
    }
    if(mark){fence=mark;fenceBlock=[raw];visible.push('');continue;}
    const inline=s.match(/^(?:#{1,6}\s+)?(?:\*\*)?expected (?:behaviou?r|outputs?|results?|outcome)(?:\*\*)?\s*:(?:\*\*)?\s*(.*)$/i);
    if(inline) {
      skip=false;want=true;first=false;
      visible.push('## Requirements',inline[1]);
      continue;
    }
    const heading=s.match(/^(?:#{1,6}\s+(.+)|\*\*\s*(.+?)\s*\*\*:?)$/);
    if(heading) {
      const name=(heading[1]||heading[2]).trim();
      skip=/^(?:environment|system information|initial checks|checklist|.*version checks|installed versions|.*\bOS version|output of .*show_versions|(?:error )?logs?|traceback|stack trace|steps to reproduce|to reproduce|reproducible example|code sample|example code|minimal (?:complete|code))\b/i.test(name);
      want=/^expected (?:behaviou?r|outputs?|results?|outcome)\b/i.test(name);
      if(first&&!skip&&!want&&!/^(?:requirements?|description|bug|issue|new interfaces?|summary|background|context)$/i.test(name))title=name;
      first=false;
      visible.push(skip?'':want?'## Requirements':'## '+name);
      continue;
    }
    if(skip||/^[-*]\s+\[[ xX]\]\s+(?:I\b|we\b)/i.test(s)||/^<\/?(?:details|summary)\b/i.test(s)) {
      visible.push('');continue;
    }
    if(first&&s) {title=s;first=false;visible.push('');continue;}
    visible.push(raw);
  }
  const entries=new Map();
  function add(row) {
    if(row.quote&&task.includes(row.quote))entries.set(row.quote,row);
  }
  // Give an issue title its own address. This also avoids promoting every
  // descriptive line to a requirement when the issue has no imperative verbs.
  const lead=title?['## Requirements',title,'## Description']:[];
  for(const row of requirementCatalog([...lead,...visible].join('\n'),{includeProse:true}))add(row);
  for(const quote of expected)add({quote,kind:'public_task'});
  if(!entries.size)return requirementCatalog(task,{includeProse:true});
  return [...entries.values()].map((q,i)=>({...q,id:'Q'+(i+1)}));
}

// The baseline is a read-only copy of the synthetic initial public Git tree.
// No network, hooks, repository config from the mutable checkout or grader data.
export async function publicChanges(root,base='/opt/evo-base') {
  const git=async args=>(await run('git',['--no-pager','--no-optional-locks','--git-dir='+base,'--work-tree='+root,
    '-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',...args],{
    cwd:root,env:{PATH:'/usr/bin:/bin:/opt/miniconda3/bin',LC_ALL:'C',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null'},
    timeout:5000,maxBuffer:512*1024})).stdout;
  try {
    const names=(await git(['diff','--name-only','-z','HEAD','--','.'])).split('\0').filter(Boolean);
    const added=(await git(['ls-files','-z','--others','--exclude-standard','--','.'])).split('\0')
      .filter(name=>name&&name!=='EVO_TASK.md');
    const files=[...names,...added].sort((a,b)=>Number(testPath(a))-Number(testPath(b)));
    const selected=names.filter(n=>!testPath(n)).slice(0,4);
    const diff=selected.length?await git(['diff','--no-ext-diff','--no-textconv','--no-color','-U10','HEAD','--',
      ...selected.map(n=>':(literal)'+n)]):'';
    const edits=diff.split('\n').filter(line=>/^\+(?!\+\+)/.test(line));
    const risks=[];
    if(edits.some(l=>/\b(?:if|elif|case|switch)\b/.test(l))&&edits.some(l=>/\breturn\b/.test(l)))
      risks.push('New conditional return. Which adjacent public path still follows the original implementation?');
    if(edits.some(l=>/\b(?:str|repr|format|encode|decode|serialize|asdict|dumps|loads)\s*\(/.test(l)))
      risks.push('Representation change. Check exact type and value round-trip at the producer and consumer, including values already in the target form.');
    return {files:files.slice(0,12).map(n=>n.slice(0,180)),diff:diff.slice(0,4200),risks,
      partial:added.length>0||selected.length<names.length||diff.length>4200||files.length>12};
  } catch {return {partial:true,unavailable:true};}
}

const text=x=>typeof x==='string'&&!!x.trim();
// Presentation flags and Python bytecode settings cannot create a contrast.
// Leave unfamiliar shell syntax intact rather than guessing at equivalence.
function behavior(command) {
  const [kind,exe,args]=commandIdentity(command);
  if(kind!=='literal')return command;
  let program=exe.split('/').pop(),argv=[...args];
  if(/^python[0-9.]*$/.test(program)) {
    while(['-B','-u'].includes(argv[0]))argv.shift();
    if(argv[0]==='-m'&&argv[1]==='pytest') {program='pytest';argv.splice(0,2);}
    else if(argv[0]==='-c')return argv.slice(1).join('\n').replace(/(?:^|;)\s*print\(\s*(['"])[^'"]*\1\s*\)\s*/g,'').trim();
  }
  if(program==='pytest' || program==='py.test') {
    program='pytest';
    argv=argv.filter(x=>!/^-(?:[qvs]+|-quiet|-verbose|-color=.*|-tb=.*|-no-header|-no-summary)$/.test(x));
  }
  return [program,...argv].join(' ');
}
// Validate plan structure before execution. The result still depends on the
// public oracle and fresh, independently executed receipts at verdict time.
export function challengeError(plan) {
  if(!plan.checks.length)return null;
  const [primary,challenge]=plan.checks;
  if(plan.checks.length!==2||verificationKey(primary.arguments)===verificationKey(challenge.arguments)||
     behavior(primary.arguments.command)===behavior(challenge.arguments.command))
    return 'Provide two different public checks, a reproduction and a contrast, or explicitly request missing information.';
  const c=challenge.contrast;
  if(![c?.risk,c?.variation,c?.probe,c?.oracle].every(text)||c.probe.trim().length<3||
     !challenge.arguments.command.includes(c.probe.trim())||primary.arguments.command.includes(c.probe.trim()))
    return 'The second check needs contrast {risk,variation,probe,oracle}. Copy probe from its distinctive input, branch or test selector in the second command only.';
  for(const check of plan.checks) {
    const sources=check.provenance?.sources;
    if(!Array.isArray(sources)||!check.requirement_quotes.every(q=>sources.some(s=>s?.kind==='task'&&s.quote===q)))
      return 'Each tested requirement must be cited in the same check via provenance.sources with kind task and requirement_ref.';
    const cmd=check.arguments.command;
    if(/\bassert\s+(?:True|False|None|\d+)(?:\s*(?:==|!=|is|<|>)\s*(?:True|False|None|\d+))?\s*(?:[;,'"]|$)/.test(cmd))
      return 'A constant assertion cannot verify the public behavior. Observe the actual implementation.';
    if(!check.stdout_contains.length&&!/\b(?:assert\s+|raise\s+|(?:pytest|unittest)\b|assert\w+\s*\()/.test(cmd)
       &&!/\bpython\S*\s+(?:-B\s+)?[^\s'"]+\.py\b/.test(cmd))
      return 'A silent inspection cannot prove behavior. Use a targeted test, assertions or an exact expected output marker.';
  }
  return null;
}

export function contrastCovered(verdict,receipts) {
  return receipts.length===2 && new Set(receipts.map(r=>r.evidence_id)).size===2 &&
    receipts.every(r=>r.evidence_id&&r.passed&&r.check_available&&r.executed_in_review&&!r.reused_current_receipt&&
      r.basis?.level==='attributed_correctness_basis'&&Array.isArray(verdict.requirement_evidence)&&
      verdict.requirement_evidence.some(m=>text(m?.reason)&&Array.isArray(m.evidence_ids)&&
        m.evidence_ids.includes(r.evidence_id)&&r.requirement_quotes.includes(m.requirement_quote)&&
        verdict.requirements.includes(m.requirement_quote)));
}
