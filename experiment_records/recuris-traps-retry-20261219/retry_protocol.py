"""Additional metered attempts only for the single witnessed SSE mismatch."""
HELPER="""
function isolatedDeltaMismatch(reason,issue) {
  return reason==='invalid_gpt_tool_arguments' &&
    issue?.started===1 && issue.done===1 && issue.terminal===1 &&
    Array.isArray(issue.issues) && issue.issues.length===1 && issue.issues[0]==='delta_done_mismatch';
}
"""
def patched(s,worker):
    def replace(a,b):
        nonlocal s
        if s.count(a)!=1:raise ValueError('unexpected transport version at '+a)
        s=s.replace(a,b)
    if worker:
        replace("if (!attempt && !blocked && !init.signal?.aborted &&", """
        const mismatch=isolatedDeltaMismatch(reason,result?.toolIssue) &&
          !result.conflictingIds && !result.body && ctx.role==='solver';
        if ((attempt===0 || (attempt<3 && mismatch)) && !blocked && !init.signal?.aborted &&""")
        replace("event('stream_retry', { lease, reason, next_attempt:1, output_delivered:false });","""event('stream_retry', { lease, reason, next_attempt:attempt+1, output_delivered:false });
          if(attempt>0){
            const {setTimeout:sleep}=await import('node:timers/promises');
            await sleep(attempt*1500,undefined,{signal:init.signal});
          }""")
        replace("regenerate once,","regenerate within the metered bound,")
    replace("q.attempt!==1 || prior?.request.attempt!==0 ||", """!Number.isSafeInteger(q.attempt) || q.attempt<1 || q.attempt>3 ||
        prior?.request.attempt!==q.attempt-1 ||
        (q.attempt>1 && (q.role!=='solver' || prior.response?.status!==200 ||
          prior.response.conflicting_ids || prior.response.usage_state!=='known' ||
          prior.llm_identity?.returned_model!==model ||
          !isolatedDeltaMismatch(prior.response.code, prior.response.tool_issue))) ||""")
    replace('prior.stream_retry.next_attempt!==1','prior.stream_retry.next_attempt!==q.attempt')
    return s+HELPER
