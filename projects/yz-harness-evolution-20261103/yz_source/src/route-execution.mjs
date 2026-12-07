// Route selection is a proposal. Only observed native actions plus an attributed
// Monitor assessment can establish implementation; none of these award task success.
const copy=structuredClone;
const text=x=>typeof x==='string'&&x.trim().length>0&&x.length<=1600;
const check=(ok,message)=>{if(!ok)throw new Error(message);};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const ops=new Set(['click','doubleClick','tripleClick','rightClick','middleClick','moveTo','moveRel',
  'dragTo','dragRel','scroll','hscroll','vscroll','hotkey','press','keyDown','keyUp','type','clipboard','sleep','mouseDown','mouseUp']);
const pointer=new Set(['click','doubleClick','tripleClick','rightClick','middleClick','moveTo','moveRel','dragTo','dragRel']);
const passive=new Set(['sleep','moveTo','moveRel','clipboard']);
const literals=x=>x===null||typeof x==='string'||typeof x==='boolean'||Number.isFinite(x)||
  Array.isArray(x)&&x.every(v=>!Array.isArray(v)&&literals(v));
const terminal=a=>a&&['evaluated','unimplemented','inconclusive','superseded','closed'].includes(a.status);

export function validateActionPattern(pattern) {
  check(Array.isArray(pattern)&&pattern.length>0&&pattern.length<=8,'action_pattern needs 1-8 operations');
  for(const p of pattern) {
    check(p&&ops.has(p.op)&&Object.keys(p).every(k=>['op','args'].includes(k)),'invalid action_pattern operation');
    check(p.args===undefined||Array.isArray(p.args)&&p.args.length<=8&&p.args.every(literals),'action_pattern args must be literal values');
    if(!pointer.has(p.op)&&!['scroll','hscroll','vscroll','sleep'].includes(p.op))
      check(p.args?.length>0,'keyboard/text action_pattern requires exact args');
  }
  check(pattern.some(p=>!passive.has(p.op)),'waiting, movement or clipboard alone cannot implement a route');
}

export function executionDecision(answer,planner,supplied) {
  if(!planner.active())return {kind:'initial'};
  const d=answer.execution_decision;
  check(d&&['switch','continue','local_repair','environment_recovery'].includes(d.kind)&&text(d.reason),
    'execution_decision needs kind and reason');
  check(Array.isArray(d.evidence_ids)&&d.evidence_ids.length>0&&d.evidence_ids.length<=4&&new Set(d.evidence_ids).size===d.evidence_ids.length&&
    d.evidence_ids.every(id=>supplied[id]?.executed===true&&supplied[id]?.semanticRoute===planner.state.active||
      planner.state.pending?.kind==='control_rejection_stall'&&supplied[id]?.controlEvent===true),
    'execution_decision needs supplied executed evidence from the current route');
  if(d.kind==='continue')check(!planner.state.pending||planner.state.pending.kind==='route_window',
    'anomaly needs switch, local_repair or environment_recovery');
  if(d.kind!=='switch')check(text(d.next_step),'retained route needs a concrete next_step');
  return copy(d);
}

export function switchContract(answer,normalized,oldRoute,supplied,obligations=[]) {
  const c=answer.execution_decision?.contract;
  check(c&&text(c.route_id)&&text(c.change)&&text(c.expected_observation),
    'switch contract needs route_id, change and expected_observation');
  const goal=c.goal_test,known=new Set(obligations.map(o=>o.id));
  check(goal&&Array.isArray(goal.goal_ids)&&goal.goal_ids.length>0&&
    new Set(goal.goal_ids).size===goal.goal_ids.length&&goal.goal_ids.every(id=>known.has(id)),
    'switch goal_test needs existing original-task obligation IDs');
  for(const key of ['missing_evidence','hypothesis','support_when','refute_when'])
    check(text(goal[key]),`switch goal_test needs ${key}`);
  check(goal.support_when.trim()!==goal.refute_when.trim(),'goal_test needs distinguishable support/refutation conditions');
  const incoming=(answer.new_routes??answer.routes??[]).filter(r=>!oldRoute.routes.some(x=>x.id===r.id));
  const index=incoming.findIndex((r,i)=>(r.id??`N${i+1}`)===c.route_id);
  const route=index<0?c.route_id:normalized.routes[index]?.id;
  check(route===normalized.selected_route_id,'switch contract must describe the selected route');
  check(Array.isArray(c.action_pattern)&&c.action_pattern.length>0&&c.action_pattern.length<=8,
    'switch contract needs 1-8 ordered action_pattern entries');
  for(const p of c.action_pattern) {
    check(p&&ops.has(p.op)&&Object.keys(p).every(k=>['op','args'].includes(k)), 'invalid action_pattern operation');
    check(p.args===undefined||Array.isArray(p.args)&&p.args.length<=8&&p.args.every(literals), 'action_pattern args must be literal values');
    // Keyboard/text patterns must specify what to press/type, not merely a class.
    if(!pointer.has(p.op)&&!['scroll','hscroll','vscroll','sleep'].includes(p.op))
      check(p.args?.length>0,'keyboard/text action_pattern requires exact args');
  }
  check(c.action_pattern.some(p=>!passive.has(p.op)),'waiting, movement or clipboard alone cannot implement a route');
  const max=c.max_actions??3;
  check(Number.isSafeInteger(max)&&max>=1&&max<=6,'max_actions must be 1-6');
  check(JSON.stringify(c).length<=6000,'switch contract too large');
  return {version:2,goal_test:copy(goal),route_id:route,change:c.change,expected_observation:c.expected_observation,
    dimension:normalized.contrast.dimension,action_pattern:copy(c.action_pattern),max_actions:max,
    baseline_evidence_ids:answer.execution_decision.evidence_ids.filter(id=>supplied[id]?.executed)
      .sort((a,b)=>Number(a.slice(1))-Number(b.slice(1)))};
}

function matches(pattern,actual) {
  return pattern.op===actual.op&&(pattern.args===undefined||same(pattern.args,actual.args));
}
export function matchActions(contract,ids,evidence) {
  const stream=ids.flatMap(id=>{
    const e=evidence[id];
    return e?.executed&&e.receipt_status!=='failure'?(e.action?.operations??[]).map(op=>({id,op})):[];
  });
  const matched=[];let next=0;
  for(const x of stream)if(matches(contract.action_pattern[next],x.op)) {
    matched.push(x);if(++next===contract.action_pattern.length)return matched;
  }
  return null;
}

export class RouteExecution {
  constructor(taskId,state=null) {
    check(!state||state.version===1&&state.task_id===taskId,'incompatible route execution checkpoint');
    this.state=copy(state??{version:1,task_id:taskId,next_id:1,active:null,history:[],last_decision:null,
      counts:{proposed:0,implemented:0,evaluated:0,supported:0,refuted:0,unimplemented:0,inconclusive:0}});
    for(const key of ['hypothesis_evaluated','hypothesis_supported','hypothesis_refuted','goal_progress'])
      this.state.counts[key]??=0;
    this.events=[];
  }
  event(type,data){this.events.push({type,...copy(data)});}
  drain(){return this.events.splice(0);}
  snapshot(){return copy(this.state);}
  active(){return this.state.active;}
  pending(){return !!this.active()&&!terminal(this.active());}
  references(){const a=this.active();return a?(terminal(a)?a.evidence_ids.slice(-1):
    [...new Set([...a.contract.baseline_evidence_ids,...a.evidence_ids])]):[];}
  needsReview(){const a=this.active();return this.pending()&&a.evidence_ids.length>0&&a.last_observation_step>a.last_review_step;}
  view(){return {enabled:true,active:copy(this.active()),last_decision:copy(this.state.last_decision),
    counts:copy(this.state.counts),semantics:'implementation is an evidence-linked Monitor judgment with native-action guards; task success and information gain are not inferred'};}
  plan(from,to,decision,contract,step) {
    this.state.last_decision={...copy(decision),step,from,to};
    if(from===to||!from) {
      if(this.active()&&terminal(this.active()))this.active().replan_requested=false;
      this.event('route_retained',{route_id:to,kind:decision.kind,next_step:decision.next_step??null});return;
    }
    const previous=this.active();
    if(previous) {
      if(!terminal(previous)){previous.status='superseded';previous.end_reason='superseded before assessment';}
      this.state.history.push(copy(previous));this.state.history=this.state.history.slice(-32);
    }
    const attempt={id:`RX${this.state.next_id++}`,from,route_id:to,created_step:step,status:'pending',
      contract:copy(contract),evidence_ids:[],last_observation_step:step,last_review_step:step,
      implemented:false,outcome:'unknown',reviews:[],replan_requested:false,replan_emitted:false};
    this.state.active=attempt;this.state.counts.proposed++;
    this.event('route_switch_proposed',{attempt:copy(attempt)});
  }
  observe(row,attemptId,step) {
    const a=this.active();
    if(!this.pending()||a.id!==attemptId||row.semanticRoute!==a.route_id)return;
    check(row.executed===true&&row.complete===true,'route attempt needs an observed executed transition');
    if(!a.evidence_ids.includes(row.id))a.evidence_ids.push(row.id);
    a.last_observation_step=step;
  }
  review(value,{evidence,supplied,step}) {
    const a=this.active();
    check(this.needsReview(),'no unreviewed route execution attempt');
    check(value&&value.attempt_id===a.id&&value.route_id===a.route_id,'stale or missing route_execution_review');
    check(['implemented','preparing','deviated','uncertain','local_repair'].includes(value.status)&&
      text(value.reason)&&text(value.observed_difference),'route review needs status, observed_difference and reason');
    const ids=value.evidence_ids,latest=a.evidence_ids.at(-1);
    check(Array.isArray(ids)&&ids.length>0&&new Set(ids).size===ids.length&&ids.includes(latest)&&
      ids.every(id=>a.evidence_ids.includes(id)&&supplied.evidence_ids.includes(id)&&evidence[id]?.executed===true&&
        evidence[id].semanticRoute===a.route_id&&evidence[id].route_attempt_id===a.id),
      'route review needs latest and only observed evidence from this attempt');
    check(Array.isArray(value.frame_ids)&&value.frame_ids.length>0&&
      value.frame_ids.every(id=>supplied.frame_ids.includes(id))&&
      ids.every(id=>evidence[id].frame_ids.every(fid=>value.frame_ids.includes(fid))),
      'route review must inspect both frames of every cited transition');
    check(['supported','refuted','unknown'].includes(value.outcome),'route review needs outcome');
    if(value.outcome!=='unknown')check(text(value.outcome_reason),'evaluated route needs outcome_reason');
    const ordered=a.evidence_ids.filter(id=>ids.includes(id)),matched=matchActions(a.contract,ordered,evidence);
    let status=value.status,guard=null;
    if(status==='implemented'&&!a.implemented) {
      check(matched,'claimed implementation lacks the contracted native action sequence');
      // A coordinate/timing edit to the same mouse gesture cannot prove a new
      // mechanism. Target/hypothesis changes still require visual interpretation.
      if(a.contract.dimension==='mechanism') {
        const mouseOnly=matched.every(x=>pointer.has(x.op.op));
        const comparison=mouseOnly?{action_pattern:matched.map(x=>({op:x.op.op}))}:a.contract;
        if(matchActions(comparison,a.contract.baseline_evidence_ids,evidence)) {
          status=mouseOnly?'local_repair':'deviated';
          guard=mouseOnly?'same_pointer_gesture_only; changed coordinates do not establish a new workflow':
            'contracted_behavior_already_observed_on_previous_route; a new mechanism is not established';
        }
      }
    }
    check(value.outcome==='unknown'||a.implemented||status==='implemented',
      'an unimplemented route cannot have a supported/refuted outcome');
    const goal=value.goal_assessment;
    if(a.contract.version===2) {
      check(goal&&['progress','none','unknown'].includes(goal.status)&&text(goal.reason),
        'route review needs independent goal_assessment status and reason');
      check(Array.isArray(goal.goal_ids)&&new Set(goal.goal_ids).size===goal.goal_ids.length&&
        goal.goal_ids.every(id=>a.contract.goal_test.goal_ids.includes(id)),
        'goal_assessment must reference contracted original-task goals');
      check(Array.isArray(goal.evidence_ids)&&new Set(goal.evidence_ids).size===goal.evidence_ids.length&&
        goal.evidence_ids.every(id=>ids.includes(id)&&evidence[id].receipt_status!=='failure'),
        'goal_assessment needs cited successful/unknown-receipt evidence from this review');
      if(goal.status==='progress')check(goal.goal_ids.length>0&&goal.evidence_ids.length>0&&text(goal.new_evidence),
        'goal progress needs goal IDs, observed evidence and new_evidence');
    }
    a.last_review_step=step;
    const review={...copy(value),status,guard,step,assessment_source:'monitor_model_judgment',native_pattern_matched:!!matched};
    a.reviews.push(review);a.reviews=a.reviews.slice(-8);
    this.event('route_execution_reviewed',{attempt_id:a.id,review});
    if(a.contract.version===2) {
      a.goal_assessment=copy(goal);
      this.event('route_goal_assessed',{attempt_id:a.id,assessment:copy(goal),
        assessment_source:'monitor_model_judgment',task_success:null});
      if(goal.status==='progress'&&!a.goal_progress_recorded) {
        a.goal_progress_recorded=true;this.state.counts.goal_progress++;
      }
    }
    if(status==='implemented'&&!a.implemented) {
      a.implemented=true;a.status='implemented';a.implementation_evidence_ids=ids;
      this.state.counts.implemented++;
      this.event('route_switch_implemented',{attempt_id:a.id,route_id:a.route_id,evidence_ids:ids,
        pattern_evidence_ids:[...new Set(matched.map(x=>x.id))],semantic_validity:'monitor_model_judgment',task_success:null});
    }
    if(a.implemented&&value.outcome!=='unknown') {
      a.status='evaluated';a.outcome=value.outcome;a.outcome_reason=value.outcome_reason;
      this.state.counts.evaluated++;this.state.counts[value.outcome]++;
      const scope=a.contract.version===2?'goal_linked_hypothesis':'legacy_local_observation';
      this.event('route_switch_evaluated',{attempt_id:a.id,outcome:a.outcome,evidence_ids:ids,
        evaluation_scope:scope,task_success:null});
      if(a.contract.version===2) {
        this.state.counts.hypothesis_evaluated++;this.state.counts[`hypothesis_${a.outcome}`]++;
        this.event('route_hypothesis_evaluated',{attempt_id:a.id,outcome:a.outcome,
          goal_ids:a.contract.goal_test.goal_ids,evidence_ids:ids,reason:a.outcome_reason,task_success:null});
      }
      if(a.outcome==='refuted')a.replan_requested=true;
    } else if(status==='local_repair'&&!a.implemented) {
      this.finish('unimplemented','observed change is a local repair; macro change unproven');
    } else if(a.evidence_ids.length>=a.contract.max_actions) {
      this.finish(!a.implemented&&status==='deviated'?'unimplemented':'inconclusive',
        a.implemented?'route executed; expected effect remains unknown':'route implementation not established within the observation window');
    }
  }
  finish(status,reason) {
    const a=this.active();if(!this.pending())return;
    a.status=status;a.end_reason=reason;a.replan_requested=true;
    if(status in this.state.counts)this.state.counts[status]++;
    this.event('route_execution_unresolved',{attempt_id:a.id,route_id:a.route_id,status,reason,route_refuted:false});
  }
  unavailable(step,reason) {
    if(!this.pending())return;
    this.active().last_review_step=step;
    this.event('route_execution_review_unavailable',{attempt_id:this.active().id,reason});
    if(this.active().evidence_ids.length>=this.active().contract.max_actions)this.finish('inconclusive','Monitor unavailable at route observation limit');
  }
  replan() {
    const a=this.active();if(!a?.replan_requested||a.replan_emitted)return null;
    a.replan_emitted=true;
    return {kind:a.outcome==='refuted'?'route_effect_refuted':'route_execution_unresolved',evidence_ids:[...a.evidence_ids]};
  }
  close(reason) {
    if(this.pending()){this.active().status='closed';this.active().end_reason=reason;
      this.event('route_execution_closed',{attempt_id:this.active().id,reason,implemented:this.active().implemented});}
  }
}

export const EXECUTION_RULES={
  planner:`Route-execution protocol overrides the old forced-different-route rule.
When an active route exists, return execution_decision:{kind:"switch|continue|local_repair|environment_recovery",
reason:"evidence-based diagnosis",evidence_ids:["executed current-route E IDs"],next_step:"concrete retained-route instruction"}.
continue is allowed on a periodic review. Local repairs (including coordinates) and environment recovery
may KEEP the current route even after a stall; use new_routes:[] and evaluate the active route highest.
A refuted route premise cannot be retained. Preserve the original task and known successful subgoals.
For switch, additionally include execution_decision.contract:{route_id:"selected N or D ID",
change:"specific decision/behavior changing from the prior route",expected_observation:"local observable UI effect",
goal_test:{goal_ids:["existing G IDs from obligations"],missing_evidence:"what evidence the original task still lacks",
hypothesis:"how this route can obtain or test that evidence",support_when:"discriminating observable evidence",
refute_when:"observable evidence that contradicts this bounded hypothesis"},
action_pattern:[{op:"hotkey",args:["ctrl","f"]},{op:"type",args:["actual search query"]}],max_actions:3}.
Tie goal_test to the immutable original task; do not invent or weaken its requirements. Distinguish navigating
to a page from obtaining the missing evidence. For top search terms, product results or spelling suggestions
do not establish a popularity ranking. A useful negative test is allowed; lack of results during loading or
a server error is unknown, not evidence that the feature does not exist. Do not promise task completion.
The contract must describe the highest-scored selected route. action_pattern is an ordered subsequence
of actual native operations across 1-6 observed action batches; choose a realistic short window including
preparation. Supported ops: click,doubleClick,tripleClick,rightClick,middleClick,moveTo,moveRel,dragTo,
dragRel,scroll,hscroll,vscroll,hotkey,press,keyDown,keyUp,type,clipboard,sleep,mouseDown,mouseUp.
type normalizes write/typewrite; clipboard normalizes pyperclip.copy. Keyboard/text args must be exact
literal arrays; pointer args may be omitted because grounding chooses coordinates. sleep/movement/clipboard
alone cannot witness a route. A coordinate-only change of the same gesture cannot establish a new mechanism.
Route IDs, prose, action dispatch and Solver assertions never count as implemented exploration.
Inspect route_execution.active: unresolved implementation does not refute the route; fix the execution or
choose a better grounded alternative. Do not keep generating new route names for the same local repair.`,
  solver:`route_execution specifies the selected route's required behavioral change and expected observation.
Only pending/implemented attempts have an active contract; terminal attempts are historical assessments.
The latest retained-route decision's next_step supersedes a terminal attempt's old instructions.
Implement its action_pattern in the real GUI, allowing necessary preparation. last_decision.next_step can
specify a local repair on the same route. If the target or prerequisite is absent, inspect it and report the
concrete obstacle. Renaming a plan or asserting compliance does not implement it. Preserve the user task.`,
  monitor:`When route_execution_review_required=true, additionally return route_execution_review:
{attempt_id:"active RX ID",route_id:"active route ID",status:"implemented|preparing|deviated|uncertain|local_repair",
evidence_ids:["actual E IDs from this attempt, including its latest"],frame_ids:["both before/after frames for every cited E"],
observed_difference:"what actually changed in behavior and UI relative to baseline",reason:"visual/action basis",
outcome:"supported|refuted|unknown",outcome_reason:"evidence testing goal_test.hypothesis against support_when/refute_when",
goal_assessment:{status:"progress|none|unknown",goal_ids:["contracted G IDs, or empty if no progress"],
evidence_ids:["E IDs cited in this review"],new_evidence:"specific newly observed original-task evidence, required for progress",
reason:"explain which original-task evidence gap was reduced, or why none/unknown"}}.
For version 2 contracts, outcome tests the goal-linked hypothesis, not merely expected_observation. Independently
assess original-task progress; a supported hypothesis need not complete a goal, and a refuted hypothesis may
still provide useful information without supplying goal evidence. Opening a page, executing an action, route
renaming or repeating a model assertion cannot by itself establish goal progress. Check actual pixels against
the ORIGINAL requirement and missing_evidence. Product results do not prove top search-term rankings.
Loading, missing visibility and server errors generally leave the hypothesis unknown. Bound any refutation
to what was actually tested. For legacy contracts without version=2, outcome retains its old local-effect
meaning and goal_assessment is optional; never upgrade old local-effect statistics to hypothesis/goal success.
Compare raw baseline screenshots/actions with this attempt. Cite ALL action batches witnessing the ordered
action_pattern when first claiming implemented. Inspect native operations, not action descriptions or route
labels. Ground click targets in the screenshots. A coordinate correction of the same target/workflow is
local_repair; preparation is not yet implementation. Expected effect and implementation are separate:
an implemented route can have unknown or refuted outcome; lack of execution cannot refute the route.
No information gain or task success is inferred from a route change. Keep ambiguity explicit. Do not pad
evidence with unrelated transitions; only cite currently supplied evidence/images.`
};
