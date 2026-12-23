import {project,usable} from './route-observation.mjs';
import {edit,learnSpan,novel,read,scan,takeProbe} from './route-probes.mjs';

const alarms=new Set(['monitor_stalled','failed_check_loop','repeated_observation_loop','repeated_failure_family']);
const preference={
  switch:'Compare a genuinely different premise or mechanism to the current route. Prefer a discriminating experiment over further inspection. Keep the current route if better supported.'
};

// The parent rule was trained on complete read loops. Test the current suffix,
// not every action since the last Planner call.
export function advance(rule,{count,window,pending,rows}) {
  if (!rule || pending || count>=window || count<rule.span || rows.length<rule.span) return false;
  const tail=scan(rows).slice(-rule.span);
  if(tail.length!==rule.span)return false;
  const ids=tail.map(r=>JSON.stringify([r.tool,r.key,r.result]));
  return new Set(ids).size<=rule.distinct && ids.slice(0,-1).includes(ids.at(-1));
}

function classify(rows,block) {
  const last=rows.at(-1);
  if(!last?.known || last.test==='pass')return null;
  if(scan(rows).length>=block)return 'inspection';
  for(const r of rows.slice(-block).reverse()){
    if(!r.known || r.test==='pass')return null;
    if(r.failure || r.test==='fail')return 'diagnosis';
    if(r.changed || ['edit','write'].includes(r.tool))return 'implementation';
  }
  return null;
}

// A trial starts when a direction is selected or the Solver is actually
// allowed to continue. The initial route is not a switch. Only later,
// revision-bound actions can earn feedback. State lives in the task checkpoint.
export class RouteEvolution {
  constructor(state,policy,emit,window=12) {
    this.s=state;this.p=policy;this.emit=emit;this.window=window;
    if(state.policy && state.policy!==policy.id)throw Error('R5.2 policy changed on resume');
    state.policy=policy.id;
    state.scores??={};state.rewards??=[];state.serial??=0;
  }
  trial(t,state,action) {
    if(!state || !action)return;
    t.trial={id:++this.s.serial,state,action,start:t.count,origin:t.rows.at(-1)?.id??null};
  }
  selected(row) {
    const s=this.s,p=s.proposal;
    const valid=row.source==='planner' && p?.revision===row.revision && p.from===row.from;
    const action=!row.from?null:row.from===row.to?'stay':'switch';
    const adopted=!!(valid && p.action===action && action);
    const t=s.turn={revision:row.revision,route:row.to,adopted,advanced:!!(valid && p.advanced),
      rows:[],count:0,checked:0,executed:false};
    if(valid)this.trial(t,p.state,action);
    s.proposal=null;
    this.emit('r5_selection',{revision:t.revision,route:t.route,source:row.source,action,adopted,
      advanced:t.advanced,context:valid?p.state:null,policy:this.p.id});
  }
  receipt(binding,row) {
    this.observe(binding,project(row,binding.reconnaissance));
  }
  probe(options) {
    return takeProbe(this.s,this.p,options,this.emit);
  }
  observe(binding,r) {
    const t=this.s.turn;
    if(!t || t.closed || binding.revision!==t.revision || binding.route!==t.route)return;
    if(!r.id || t.rows.some(x=>x.id===r.id))return;
    t.count++;
    if(t.probe){
      this.emit('r52_next_action',{...t.probe,id:r.id,tool:r.tool,usable:!!(usable(r)&&r.known),
        test:r.test??null,changed:r.changed,causal_effect_unknown:true});
      delete t.probe;
    }
    delete t.green;
    if(!usable(r) || !r.known) {
      this.settle(t,0,'unusable_receipt');
      t.rows=[];delete t.edited;delete t.failed;return;
    }
    if(t.rows.length && r.before!==t.rows.at(-1).after){
      this.settle(t,0,'scope_discontinuity');
      t.rows=[];delete t.edited;delete t.failed;
    }
    if(this.p.learning!==false && !this.p.fixed)learnSpan(this.s,this.p.inspection,t.rows,r,this.emit);
    if(r.test==='fail' || r.failure || (r.exitCode!=null && r.exitCode!==0)){
      t.failed=r.test==='fail' && r.key?{key:r.key,id:r.id}:null;
      delete t.edited;
    }else if(edit(r))t.edited=r.id;
    // A test itself may change files. Its observed result can guide a
    // follow-up, but never certifies the state after the test.
    else if(r.test==='pass' && r.key && t.edited){
      const recovered=t.failed?.key===r.key;
      t.green={id:r.id,recovered,edit:t.edited,failed:recovered?t.failed.id:null};
      this.emit('r52_check_transition',{...t.green,revision:t.revision,testChangedScope:r.changed});
      delete t.failed;
    }
    t.rows.push(r);
    if(t.rows.length>32)t.rows.shift();
    if(!t.executed){
      t.executed=true;
      this.emit('r5_executed',{revision:t.revision,route:t.route,adopted:t.adopted,advanced:t.advanced,
        callId:binding.callId,evidence_id:r.id});
    }
  }
  settle(t,reward,reason) {
    const q=t.trial;
    if(!q)return;
    const detail={revision:t.revision,trial:q.id,context:q.state,action:q.action,
      from:q.origin,to:t.rows.at(-1)?.id??null,actions:t.count-q.start,reward,reason};
    t.trial=null;
    this.emit('r51_feedback',detail);
    if(!reward || this.p.learning===false || this.p.fixed)return;
    const score=this.s.scores[q.state]??={stay:0,switch:0,revision:0};
    const old=score[q.action];
    score[q.action]=Math.max(-3,Math.min(3,old+reward));
    if(old===score[q.action])return;
    score.revision=q.id;
    if(reason==='same_check_recovered' && t.green?.recovered)
      t.green.credit={trial:q.id,preference:score[q.action]-score[q.action==='stay'?'switch':'stay']};
    this.emit('r5_policy_update',{...detail,scores:{...score}});
  }
  evaluate(t,trigger) {
    const q=t.trial;
    if(!q || t.count<=q.start)return;
    const evidence=t.rows.slice(-(t.count-q.start));
    const lastTest=evidence.findLastIndex(r=>r.test==='pass');
    if(lastTest>=0 && evidence.slice(lastTest+1).every(read)) {
      if(!t.green?.recovered || t.green.id!==evidence[lastTest].id || q.state==='inspection')
        return this.settle(t,0,'local_pass_only');
      const key=evidence[lastTest].key;
      if(!key || this.s.rewards.includes(key))return this.settle(t,0,'reused_test');
      this.s.rewards.push(key);
      return this.settle(t,1,'same_check_recovered');
    }
    const ids=new Set(evidence.map(r=>r.id));
    if(alarms.has(trigger?.kind) && trigger.evidence_ids?.length>=2 &&
       trigger.evidence_ids.every(id=>ids.has(id)))return this.settle(t,-1,'attributed_stall');
    if(q.state==='inspection' && evidence.length>=this.p.block && scan(evidence).length===evidence.length){
      const reads=scan(t.rows);
      const duplicate=reads.length>=2*this.p.block && !novel(reads,this.p.block);
      return this.settle(t,duplicate?-1:0,duplicate?'repeat_outputs':'distinct_outputs');
    }
    if(trigger || evidence.length>=this.window)return this.settle(t,0,'no_clear_outcome');
  }
  boundary({revision,route,count,pending,trigger,mayAdvance,progress=false}) {
    const s=this.s,t=s.turn;
    if(!t || t.closed || t.revision!==revision || t.route!==route)return false;
    if(t.checked===t.count && !trigger)return false;
    const notify=(state,decision,reason)=>{
      this.emit('r51_opportunity',{revision,route,count,state:state??'unknown',decision,reason});
      return decision==='review';
    };
    if(pending || count!==t.count) {
      if(t.pendingAt!==t.count) {
        t.pendingAt=t.count;
        notify(null,'defer','pending');
      }
      return false;
    }
    t.checked=t.count;
    if(progress)t.protectedAt=t.count;
    const state=classify(t.rows,this.p.block);
    if(progress && t.trial?.state==='inspection')this.settle(t,0,'monitor_progress');
    this.evaluate(t,trigger);
    if(trigger)return notify(state,'native',trigger.kind);
    const reads=scan(t.rows);
    const protectedNow=t.protectedAt!=null && t.count-t.protectedAt<this.p.block;
    const score=s.scores.inspection;
    const learned=state==='inspection' && score && score.switch>score.stay &&
      reads.length>=2*this.p.block && !novel(reads,this.p.block) && score.used!==score.revision;
    const loop=advance(this.p.rule,{count,window:this.window,pending,rows:t.rows});
    if(!s.advanced && mayAdvance && !protectedNow && count<this.window && (loop || learned)){
      t.requested=loop?'repeat_receipts':'repeated_output_cost';
      this.emit('r51_review_requested',{revision,reason:t.requested,count});
      return notify(state,'review',t.requested);
    }
    if(!t.trial && state)this.trial(t,state,'stay');
    return notify(state,'continue',protectedNow?'monitor_progress':!state?'no_actionable_state':
      s.advanced?'advance_spent':!mayAdvance?'cooldown':'normal');
  }
  review(trigger,revision,from,pending) {
    const s=this.s,t=s.turn;
    if(!t || t.closed || t.revision!==revision || t.route!==from)return trigger;
    t.closed=true;
    this.settle(t,0,pending?'pending':'boundary');
    if(pending || trigger.kind!=='route_window')return trigger;
    const state=classify(t.rows,this.p.block);
    if(t.requested) {
      s.advanced=true;
      this.emit('r5_review_advanced',{revision,route:from,count:t.count,reason:t.requested,policy:this.p.id});
    }
    s.proposal={revision:revision+1,from,state,advanced:!!t.requested};
    const score=s.scores[state];
    // Never convert a previous local success into a stay vote on a
    // different failure. Only a repeat at the current boundary can vote.
    if(!t.requested || state!=='inspection' || !score || score.switch<=score.stay || score.used===score.revision ||
       (t.protectedAt!=null && t.count-t.protectedAt<this.p.block))return trigger;
    const action='switch';
    score.used=score.revision;
    s.proposal.action=action;
    this.emit('r5_recommendation',{revision:revision+1,context:state,action,scores:{...score}});
    return {...trigger,exploration_preference:{context:state,action,guidance:preference[action]}};
  }
  failed() {
    this.s.proposal=null;
    this.s.turn=null;
  }
}
