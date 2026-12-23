import {actionKey, commandIdentity, stable} from './policy.mjs';
import {nonempty,knownDependency} from './memory.mjs';
import {verificationMatches} from './verification-identity.mjs';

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
  // Only classify the executable here. The identity above retains every
  // environment assignment and its value for receipt matching.
  const cmd=(args?.command??'').replace(/^(?:(?:QT_QPA_PLATFORM|DISPLAY|PYTEST_DISABLE_PLUGIN_AUTOLOAD|PYTHONPATH|PYTHONDONTWRITEBYTECODE)=[\w./:+-]+[ \t]+)+/u,'');
  const [kind,exe,argv]=commandIdentity(cmd);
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

export function worldRead(args) {
  const [kind,exe,argv]=commandIdentity(args?.command??'');
  return kind==='literal'&&/^python[\d.]*$/.test(exe.split('/').at(-1))&&
    argv[0]==='/opt/experiment/client.py'&&argv.includes('--read-only')&&argv.includes('--file');
}
