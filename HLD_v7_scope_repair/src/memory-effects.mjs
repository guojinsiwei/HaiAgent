import {actionKey, digest} from './policy.mjs';

// Correlation, never a causal gain claim. Bound by exact native call ID so
// concurrent observations cannot consume one another's memory-use receipts.
export class MemoryEffects {
  constructor(state) {
    this.state=state??{next:1,intervention:null,pending:{},events:[],stats:{}};
    this.state.stats={interventions:0,bound_actions:0,reviewed_actions:0,changed_actions:0,outcomes:0,workspace_changed:0,clean_checks:0,...this.state.stats};
  }
  emit(event,detail) {this.state.events.push({event,...detail,causal_benefit_proven:false});}
  intervene(call,ids,scope,goal=null) {
    const signature=digest([actionKey(call),ids,scope,goal]);
    if(this.state.intervention?.signature===signature)return;
    const row={id:`MI${this.state.next++}`,signature,memory_ids:ids,proposed_key:actionKey(call),proposal_call_id:call.callId,scope,goal};
    this.state.intervention=row;this.state.stats.interventions++;this.emit('memory_intervention',row);
  }
  bind(call,review,scope,associatedIds=[],goal=null) {
    if(!call.callId)return;
    const pending=this.state.intervention;
    this.state.intervention=null;
    const previous=pending&&pending.scope===scope&&(pending.goal??null)===goal?pending:null;
    const ids=[...new Set([...(previous?.memory_ids??[]),...(Array.isArray(review?.ids)?review.ids:[]),...associatedIds])];
    if(!ids.length)return;
    const row={intervention_id:previous?.id??null,memory_ids:ids,callId:call.callId,tool:call.name,
      proposal_call_id:previous?.proposal_call_id??null,proposed_key:previous?.proposed_key??null,revised_key:actionKey(call),scope,goal,
      action_changed:previous?previous.proposed_key!==actionKey(call):null,decision:review?.decision??null,
      association:review?'explicit_review':previous?'next_action_after_memory_feedback':'matched_memory_without_explicit_review'};
    this.state.pending[call.callId]=row;
    this.state.stats.bound_actions++;if(review?.ids?.length)this.state.stats.reviewed_actions++;
    this.emit('memory_action_bound',row);
  }
  finish(callId,row) {
    const use=this.state.pending[callId];if(!use)return;
    delete this.state.pending[callId];
    const changed=!!row?.before?.startsWith('sha256:')&&!!row?.after?.startsWith('sha256:')&&row.before!==row.after;
    const confirmed=!!row?.executed&&row.complete===true&&!row.nativeToolError;
    if(confirmed&&use.action_changed)this.state.stats.changed_actions++;
    this.state.stats.outcomes++;if(changed)this.state.stats.workspace_changed++;if(row?.clean)this.state.stats.clean_checks++;
    this.emit('memory_followup_outcome',{...use,action_changed:confirmed?use.action_changed:null,evidence_id:row?.id??null,observed:!!row,complete:row?.complete??false,
      workspace_changed:changed,clean_check:row?.clean??false,exitCode:row?.exitCode??null,task_success:null});
  }
  abandonPending() {this.state.intervention=null;for(const id of Object.keys(this.state.pending))this.finish(id,null);}
  drain() {return this.state.events.splice(0);}
}
