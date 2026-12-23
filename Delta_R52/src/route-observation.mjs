// Local search feedback only. This module never changes any acceptance flag.
import {digest} from './policy.mjs';

export const isRead = r => ['read','grep','glob'].includes(r.tool) || r.readOnlyShell===true;
export const usable = r => r?.executed===true && r.complete===true && !r.nativeToolError &&
  !r.jobStage && !['job_output','job_list','job_kill','list_jobs','kill_job'].includes(r.tool);

function pytestResult(r) {
  if (r.tool!=='bash' || !usable(r)) return null;
  const cmd=String(r.command??'').trim();
  // Accept a single literal invocation, optionally prefixed by environment assignments.
  // No pipelines, shell expansion, redirection or manufactured stdout.
  if (/[;&|<>\n\r$`\\]/u.test(cmd) ||
      !/^(?:[A-Za-z_]\w*=[\w./:+-]+\s+)*(?:(?:[\w./-]+\/)?python[\d.]*\s+-m\s+)?(?:[\w./-]+\/)?py\.?test(?:\s|$)/u.test(cmd)) return null;
  const line=String(r.stdout??'').trimEnd().split('\n').at(-1)??'';
  if (!/^\s*=*\s*\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?)(?:, \d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?))* in \d+(?:\.\d+)?s(?: \([^()]*\))?\s*=*\s*$/u.test(line)) return null;
  if (/\b[1-9]\d* (?:failed|errors?)\b/u.test(line)) return r.exitCode===1 ? 'fail' : null;
  return r.clean===true && r.exitCode===0 && !r.suspect && !r.pipelineNonzero &&
    /\b[1-9]\d* passed\b/u.test(line) ? 'pass' : null;
}

export function project(r,readOnlyShell=false) {
  const known=[r.before,r.after].every(v=>typeof v==='string' && v.startsWith('sha256:'));
  return {
    id:r.id,tool:r.tool,executed:r.executed,complete:r.complete,jobStage:r.jobStage,
    nativeToolError:!!r.nativeToolError,failure:!!r.failureObserved,checkStatus:r.checkStatus,
    known,changed:r.before!==r.after,scope:digest([r.before,r.after]),key:r.key?digest(r.key):null,
    before:known?digest(r.before):null,after:known?digest(r.after):null,
    result:digest([r.stdout,r.stderr,r.exitCode]),exitCode:r.exitCode,
    readOnlyShell:r.tool==='bash' && readOnlyShell===true,
    test:r.checkStatus==='public_check_passed' && r.exitCode===0 && r.clean===true ? 'pass' : pytestResult(r)
  };
}
