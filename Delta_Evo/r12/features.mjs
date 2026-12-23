// Shared by trajectory replay and the live policy. All text stays local. Only
// observed events and fixed predicates can leave the extractor.
export const FEATURE_NAMES = Object.freeze((
  'goal_unknown goal_inspect goal_change goal_verify goal_scope goal_order goal_exclude ' +
  'hypothesis_unknown hypothesis_present hypothesis_uncertain hypothesis_blocked hypothesis_consistent hypothesis_challenged ' +
  'expect_unknown expect_discover expect_change expect_check expect_match expect_mismatch ' +
  'observed_read observed_novel observed_repeat observed_miss observed_changed observed_check observed_clean observed_failed observed_incomplete ' +
  'progress_checked progress_unchecked progress_local_only progress_new_info progress_repeated_failure progress_changed_failure progress_stalled ' +
  'hypothesis_dependency hypothesis_boundary expect_isolate expect_exhaust rival memory').split(' '));

const text = x => typeof x === 'string' ? x.trim().slice(0,4096) : '';
const discover = /\b(?:diagnos\w*|discover\w*|find|found|inspect\w*|identify|identified|determin\w*|search\w*|read|retriev\w*|locat\w*|explain\w*|reveal\w*|isolat\w*|fetch\w*|list|obtain\w*|look up)\b|定位|查找|查询|识别|读取|检索|诊断|找出/i;
const change = /\b(?:chang\w*|fix\w*|writ\w*|wrote|updat\w*|add\w*|set|creat\w*|remov\w*|delet\w*|implement\w*|patch\w*|correct\w*|edit\w*|modif\w*|restore\w*|mov\w*|apply|applied|persist\w*|send|sent|sav\w*|replac\w*)\b|改变|修改|添加|写入|更新|删除|创建|修复|保存|移除/i;
const verify = /\b(?:verif\w*|test\w*|validat\w*|check\w*|confirm\w*|match\w*|assert\w*|pass\w*|succeed\w*|success\w*|resolv\w*|expect\w*)\b|验证|检查|确认|通过|匹配|成功/i;
const passGoal = /\b(?:tests?|checks?|assertions?|suite|validation|regressions?)\b.{0,42}\b(?:pass(?:es|ed|ing)?|succeed\w*|green|clean)\b|\bpass(?:es|ed|ing)? (?:the |all )?(?:tests?|checks?|suite|validation)\b|(?:测试|检查|验证).{0,8}通过/i;
const positive = x => passGoal.test(x) && !/\b(?:not|fail\w*|still|except|without passing)\b|未通过|不通过/i.test(x);
const unknown = x => !x || /^(?:n\/a|none|null|unknown|not available|未知|无)$/i.test(x);
const tentative = /\b(?:if|might|uncertain\w*|maybe|likely|suppose|assum\w*|suspect\w*|may|could|perhaps|unknown)\b|[?？]|可能|不确定|怀疑|假设/i;
const present = x => x===true || (Array.isArray(x) && x.length>0);
const changed = r => text(r.before).startsWith('sha256:') && text(r.after).startsWith('sha256:') && r.before!==r.after;
const eligible = (r,route) => r?.executed===true && !r.jobStage && !/^kz-(?:critic|rollback)-/.test(r.callId) &&
  (!route.id || !r.semanticRoute || route.id===r.semanticRoute);
function observation(r) {
  const valid = r.complete===true && !r.nativeToolError && !r.timedOut && !r.aborted;
  const read = ['read','grep','glob'].includes(r.tool) || ['read','search','listing','diff'].includes(r.category) ||
    /^[\w./-]+(?:\s+[\w./-]+)*\s+--read-only(?:\s+[\w./-]+)*$/.test(text(r.command));
  const miss = valid && (r.noMatch===true || (['grep','glob'].includes(r.tool) &&
    /^(?:no (?:matches|files)|found 0)\b/i.test(text(r.stdout))));
  const fail = valid && !miss && (r.failureObserved===true || r.checkStatus==='public_check_failed' ||
    (Number.isInteger(r.exitCode) && r.exitCode!==0));
  const passed = valid && r.checkStatus==='public_check_passed' && !fail && !miss && !r.suspect && !r.pipelineNonzero;
  const negative = fail && (r.checkStatus==='public_check_failed' || (r.category==='test' &&
    /\b[1-9]\d* failed\b|^FAILED \(failures=[1-9]\d*/im.test(text(r.stdout)+'\n'+text(r.stderr))));
  const checked = passed || negative;
  const clean = valid && !miss && !fail && !r.suspect && !r.pipelineNonzero &&
    (passed || r.clean===true || (r.exitCode===0 && r.clean!==false));
  const output = [text(r.stdout), text(r.stderr)];
  const payload = valid && output.some(Boolean) ? JSON.stringify(
    r.rawHashes?.stdout && r.rawHashes?.stderr ? [r.rawHashes.stdout,r.rawHashes.stderr] : output) : '';
  return {r,valid,read,miss,checked,fail,passed,clean,payload,edit:valid && changed(r)};
}

// Estimate information gain conservatively. A new receipt must add a previously
// unseen term from the route premise or target, not simply a different timestamp.
function newClue(route,prior,last) {
  const words = s => new Set(text(s).toLowerCase().match(/[a-z][a-z0-9_]{3,}/g) ?? []);
  const before = new Set(prior.flatMap(o=>[...words(o.r.stdout)]));
  const now = words(last.r.stdout);
  const terms = words([route.target,route.hypothesis,route.mechanism].map(text).join(' '));
  const stop = /^(?:that|with|this|from|should|will|have|must|need|into|when|then|them|were|current|target|value|function|file|test|tests|using|return|status|data|result|expected|error|false|true|null|none|which|after|before)$/;
  return [...terms].some(t=>!stop.test(t) && now.has(t) && !before.has(t));
}
function failureKey(o) {
  return text(o.r.reportedDiagnostic) || o.payload;
}

export function describe(input={}) {
  const {goal,rows,rival,memory}=input??{}, route=input?.route??{};
  const features=Object.fromEntries(FEATURE_NAMES.map(n=>[n,0]));
  const mark=(name,value)=>{ features[name]=value?1:0; };
  // Installation instructions are not part of the task objective.
  const objective=text(goal).split(/\r?\n\s*Simulated AppWorld time \d{4}-\d{2}-\d{2}T/)[0];
  const premise=text(route.hypothesis), expected=text(route.progress_signal);
  mark('goal_unknown',unknown(objective));
  mark('goal_inspect',discover.test(objective)||/^(?:what|when|which|whose|who|how|name|tell|give|show)\b/i.test(objective));
  mark('goal_change',change.test(objective)||/^(?:like|unlike|forward|pay|transfer|buy|cancel|order|schedule|put|mark|share|book|archive)\b/i.test(objective));
  mark('goal_verify',verify.test(objective));
  const exhaustive=/\b(?:every|each|all|whole|complete list|exhaust\w*|across|entire|coverage|both)\b/i;
  mark('goal_scope',exhaustive.test(objective));
  mark('goal_order',/\b(?:\w+est|most|least|more|fewer|before|after|first|last|top|sorted|order by|ranked)\b/i.test(objective.replace(/\b(?:test|request|manifest|rest|west|nest|interest|pytest|digest)\b/ig,'')));
  mark('goal_exclude',/\b(?:only|exclude\w*|excluding|without|except|unless|preserv\w*|unchanged|must not|should not)\b/i.test(objective));
  mark('hypothesis_unknown',unknown(premise));
  mark('hypothesis_present',!unknown(premise));
  mark('hypothesis_uncertain',!unknown(premise) && tentative.test(premise));
  mark('hypothesis_dependency',/\b(?:depend\w*|upstream|downstream|requires?|derived|join|referenc\w*|link\w*|maps? to|lookup|resolv\w*|propagat\w*)\b/i.test(premise));
  mark('hypothesis_boundary',/\b(?:boundar\w*|edge case|filter\w*|incorrect|mismatch\w*|wrong|empty|invalid|missing|default|absent|subset|stale|skipped)\b/i.test(premise));
  mark('expect_unknown',unknown(expected));
  mark('expect_discover',discover.test(expected));
  mark('expect_change',change.test(expected));
  mark('expect_check',verify.test(expected));
  mark('expect_isolate',/\b(?:minimal|root cause|isolate\w*|narrow\w*|reproduc\w*|distinguish\w*|pinpoint\w*|disambiguat\w*)\b/i.test(expected));
  mark('expect_exhaust',exhaustive.test(expected));
  mark('rival',present(rival));
  mark('memory',present(memory));
  // Same route-local window as the workflow proposer. Never inspect later
  // outcomes, planner verdicts, final scores or labels from a sibling branch.
  const tail=(Array.isArray(rows)?rows:[]).filter(r=>eligible(r,route)).slice(-7).map(observation);
  const last=tail.at(-1);
  mark('observed_incomplete',!last?.valid);
  if(last?.valid) {
    const {r}=last;
    const prior=tail.slice(0,-1).filter(o=>o.valid);
    const repeat=r.repeatedObservationOf || r.repeatedObservationCount>1 || r.identicalReceipt?.count>1 ||
      (r.key && last.payload && prior.some(o=>o.r.key===r.key && o.payload===last.payload &&
        o.r.exitCode===r.exitCode && o.r.after && o.r.after===r.after));
    const novel=!repeat && (last.clean || (last.read && !last.miss && !last.fail &&
      !r.suspect && !r.pipelineNonzero)) && last.payload && prior.some(o=>o.payload) &&
      prior.every(o=>o.payload!==last.payload);
    mark('observed_repeat',repeat);
    mark('observed_novel',novel);
    mark('observed_read',last.read);
    mark('observed_changed',last.edit);
    mark('observed_check',last.checked || r.category==='test');
    mark('observed_clean',last.clean);
    mark('observed_failed',last.fail);
    mark('observed_miss',last.miss);
    mark('progress_checked',last.passed);
    mark('progress_unchecked',!last.checked && (last.edit || prior.some(o=>o.edit) &&
      !prior.slice(prior.findLastIndex(o=>o.edit)).some(o=>o.checked)));
    mark('progress_local_only',last.clean && !last.passed);
    mark('progress_new_info',novel && last.read && newClue(route,prior,last));
    const previous=prior.findLast(o=>o.fail);
    const comparable=last.fail && previous && failureKey(last) && failureKey(previous);
    const sameFailure=comparable && failureKey(last)===failureKey(previous);
    mark('progress_repeated_failure',sameFailure);
    mark('progress_changed_failure',comparable && !sameFailure && r.key && previous.r.key===r.key);
    mark('progress_stalled',sameFailure || (repeat && !last.edit && !last.passed) ||
      (last.miss && prior.at(-1)?.miss));
    mark('hypothesis_blocked',last.fail && ([126,127].includes(r.exitCode) ||
      /permission denied|command not found|no such file or directory/i.test(text(r.stderr))));
    // A public check can support or challenge a *test prediction*. An edit,
    // successful shell exit, tool failure or keyword in stdout cannot do that.
    const forecast=positive(expected);
    mark('expect_match',forecast && last.passed);
    mark('expect_mismatch',forecast && last.checked && last.fail);
    mark('hypothesis_consistent',features.hypothesis_present && features.expect_match);
    mark('hypothesis_challenged',features.hypothesis_present && features.expect_mismatch);
  }
  return {features, text:FEATURE_NAMES.filter(n=>features[n]).map(n=>n.replaceAll('_',' ')).join(' | ')};
}
