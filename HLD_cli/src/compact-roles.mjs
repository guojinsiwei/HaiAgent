// Recuris-style task-local auxiliary requests. Never carry solver conversation.
export function compactRolePayload(name,payload) {
  if(!['monitor','advisor'].includes(name))return payload;
  if(name==='monitor') {
    // Keep public requirements: the caller may supply a short task excerpt.
    // Consolidate repeated guidance, never the evidence or requirement quotes.
    const {progress_accounting,progress_criteria,...current}=payload;
    payload={...current,progress_rule:'Name the unresolved public requirement with new evidence. Repeated reads, checks, formatting, or changed expectations alone are not progress; stalled requires two real observations.'};
  }
  const {panel,...rest}=payload;
  if(!panel)return rest;
  // Keep substantive supplied receipts intact for exact-quote validation.
  return {...rest,working_state:{subgoals:panel.subgoals??panel.goals??[],delivery:panel.delivery??null,
    completion:panel.completion??null,unresolved_issues:panel.structured?.unresolved_issues??[],
    semantic_direction:panel.semantic_direction??panel.semantic_planner??null},
    context_note:'Historical narrative and repeated evidence are omitted; use the supplied current evidence and request a targeted check if needed.'};
}
