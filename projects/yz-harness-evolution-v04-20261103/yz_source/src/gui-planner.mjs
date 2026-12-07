import {SemanticPlanner,normalizePlan} from '../frozen-hld-v8/src/semantic-planner.mjs';

// A protocol failure supplies no new evidence for selecting a different route.
export class GUIPlanner extends SemanticPlanner {
  acceptGUI(answer,evidence,clock,decision) {
    const original=structuredClone(this.state.pending),active=this.state.active;
    const keep=active&&['continue','local_repair','environment_recovery'].includes(decision.kind);
    // Explicit same-route recovery, on the controller's transactional draft.
    if(keep)this.state.pending={kind:'route_window',evidence_ids:original?.evidence_ids??[]};
    const normalized=normalizePlan(answer,this.state);
    if(keep&&normalized.selected_route_id!==active)throw new Error('retained-route decision must select the current route');
    if(decision.kind==='switch'&&normalized.selected_route_id===active)throw new Error('switch needs a different selected route');
    this.accept(normalized,evidence,clock);
    if(keep) {
      const row=this.state.history.at(-1);row.trigger=original;row.recovery_kind=decision.kind;
      const event=this.events.findLast(e=>e.event==='semantic_route_selected');
      if(event){event.trigger=original;event.recovery_kind=decision.kind;}
    }
    return normalized;
  }
  select(id,clock,decision) {
    const before=this.state.switches,old=this.state.active;
    super.select(id,clock,decision);
    if(this.config.routeExecutionEnabled&&old&&old!==id) {
      this.state.switches=before;this.state.proposedSwitches=(this.state.proposedSwitches??0)+1;
      this.state.history.at(-1).execution_status='proposed';
      const e=this.events.at(-1);e.event='semantic_route_switch_proposed';e.execution_status='proposed';
    }
  }
  view() {
    const value=super.view();
    if(this.config.routeExecutionEnabled&&value.metrics) {
      value.metrics.legacy_selection_switches=this.state.legacySelectionSwitches??0;
      value.metrics.switches=this.state.implementedSwitches??0;
      value.metrics.proposed_switches=this.state.proposedSwitches??0;
      value.metrics.switch_definition='observed contracted native actions plus Monitor implementation assessment; not task success';
    }
    return value;
  }
  unavailable(reason, clock) {
    const s=this.state;
    s.lastError=String(reason);s.protocolFailures=(s.protocolFailures??0)+1;
    s.lastAttemptClock=clock;
    s.phase=this.active()?'solving':'degraded';
    this.event('semantic_planner_unavailable',{reason:String(reason),active:s.active,
      fallback:'retain_active_no_reselect',pending_preserved:!!s.pending});
  }
}
