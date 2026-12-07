import {SemanticPlanner} from '../frozen-hld-v8/src/semantic-planner.mjs';

// A protocol failure supplies no new evidence for selecting a different route.
export class GUIPlanner extends SemanticPlanner {
  unavailable(reason, clock) {
    const s=this.state;
    s.lastError=String(reason);s.protocolFailures=(s.protocolFailures??0)+1;
    s.lastAttemptClock=clock;
    s.phase=this.active()?'solving':'degraded';
    this.event('semantic_planner_unavailable',{reason:String(reason),active:s.active,
      fallback:'retain_active_no_reselect',pending_preserved:!!s.pending});
  }
}
