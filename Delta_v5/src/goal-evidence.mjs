import {actionKey, commandIdentity, stable} from './policy.mjs';
import {nonempty,knownDependency} from './memory.mjs';
import {goalCheckKey,verificationMatches} from './verification-identity.mjs';

export const versionOfWorld = world => world && (Number.isSafeInteger(world.revision) || nonempty(world.revision))
  && typeof world.submitted==='boolean' ? stable([world.revision,world.submitted]) : null;

export function stableFiles(targets,row,deps) {
  return targets.length>0&&targets.every(p=>knownDependency(row.dependenciesAfter?.[p]) &&
    row.dependenciesBefore?.[p]===row.dependenciesAfter[p]&&deps?.[p]===row.dependenciesAfter[p]);
}
export function requireCurrent(item,revision,row) {
  if(!item||item.revision!==revision)throw new Error('unknown or stale goal revision');
  if(item.dependencyProblem||['blocked','deferred'].includes(item.status))throw new Error('resolve blocked goals and prerequisites first');
  if(row?.tool!=='bash'||!/^E[1-9]\d*$/.test(row.id)||!nonempty(row.arguments?.command)||
      row.command!==row.arguments.command||row.key!==actionKey({name:'bash',arguments:row.arguments})||
      row.executed!==true||row.complete!==true||row.nativeToolError||!Number.isInteger(row.exitCode)||row.jobStage&&row.jobStage!=='final')
    throw new Error('a complete native check with its original arguments is required');
  if(item.lastEvidence && Number(item.lastEvidence.slice(1))>Number(row.id.slice(1)))
    throw new Error('newer goal evidence exists');
}

// Dynamic registration deliberately excludes file inspection, print-only
// commands, wrappers and masked shell stages. A claim of coverage is never
// itself a check. The existing definition path handles other explicit tests.
export function directCheck(args) {
  const [kind,exe,argv]=commandIdentity(args?.command??'');
  if(kind!=='literal'||args.run_in_background||args.sandbox_permissions)return false;
  if(!argv.length)return /^(?:pytest|py\.test|ctest)$/.test(exe.split('/').at(-1));
  return !/^(?:echo|true|false|:|printf|cat|head|tail|grep|rg|sed|awk|pwd|ls|find|wc|stat|file|strings|touch|bash|sh|dash|zsh|env|tee|cp|mv|rm|chmod|git)$/i.test(exe.split('/').at(-1)) &&
    !argv.some(x=>['-c','-e','--eval','--help','--version','--collect-only','--dry-run','--list-tests','--no-run'].includes(x));
}

export function assertMostRecent(args,row,evidence,workspace) {
  if(Object.values(evidence).some(later=>Number(later.id?.slice(1))>Number(row.id.slice(1))&&
    verificationMatches(args,later,workspace)&&later.executed===true&&(!later.jobStage||later.jobStage==='final')))
    throw new Error('a later execution of this verification exists; bind its current result instead');
}

// The host supplies this receipt *after* checking final delivery/checker
// identity. Never infer an unwrapped command by parsing a sandbox string.
export function reviewedCheck(id, item, check, receipt, row, workspace, world) {
  const args=check?.arguments;
  const key=goalCheckKey(args,workspace);
  const registered=key===goalCheckKey(item.definition.verification?.arguments,workspace);
  if(!key||!registered&&!(Array.isArray(check.goal_ids)&&check.goal_ids.includes(id)))
    throw new Error('the public check must explicitly address the goal');
  if(!directCheck(args)||!receipt?.check_available||!receipt.observation_complete||
    receipt.execution_identity?.source!=='harness'||receipt.execution_identity?.exact_command!==true||
    receipt.execution_identity?.call_id!==row.callId||!/^kz-critic-check-\d+$/.test(row.callId)||
    receipt.evidence_id!==row.id||receipt.exitCode!==row.exitCode||
    receipt.basis?.level!=='attributed_correctness_basis'||!receipt.basis.traceable||
    !receipt.requirement_quotes?.length||stable(check.requirement_quotes)!==stable(receipt.requirement_quotes)||
    stable(receipt.command)!==stable(args)||stable(receipt.assertions?.map(a=>a.text))!==stable(check.stdout_contains)||
    !['dsh-read-only','bwrap','landlock','node-read-only'].includes(receipt.review_guard))
    throw new Error('review needs an attributable, isolated public check with an exact harness receipt');
  if(world!=null) {
    const [,cmd,argv]=commandIdentity(args.command);
    if(!/^python[\d.]*$/.test(cmd.split('/').at(-1))||argv[0]!=='/opt/experiment/client.py'||!argv.includes('--read-only')||!versionOfWorld(world))
      throw new Error('state goals require a protected public AppWorld read-back');
  }
  // Retain registered assertions for the same program. A weaker declaration
  // on a later Critic turn must not erase a previously required assertion.
  return {key,markers:[...new Set([...(registered?item.definition.verification.stdout_contains:[]),...check.stdout_contains])]};
}
