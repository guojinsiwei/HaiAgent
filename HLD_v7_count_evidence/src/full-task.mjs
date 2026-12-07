import { actionKey, commandIdentity, digest, stable } from './policy.mjs';
import { TaskMemory, nonempty, knownDependency, normalizeMemorySupport } from './memory.mjs';
import { Subgoals } from './subgoals.mjs';
import { StructuredContext, buildContext } from './structured-context.mjs';
import { extractOutcome } from './terminal.mjs';
import { matchedForegroundReceipt, observeDiagnostics, scratchFollowup } from './diagnostic-feedback.mjs';
import { Advisory } from './advisory.mjs';
import { literalFileRead } from './commands.mjs';
import {rangeReadTarget} from './workspace.mjs';
import {prefixComparisonFollowup} from './prefix-comparison.mjs';
import { configuration } from './policy.mjs';
import { MemoryEffects } from './memory-effects.mjs';
import { BackgroundJobs } from './background-jobs.mjs';
import { RecoveryClock } from './recovery-clock.mjs';
import { SubgoalController } from './subgoal-controller.mjs';
import { SemanticPlanner } from './semantic-planner.mjs';
import { CompletionLedger } from './completion.mjs';
import {validateMeasurement} from './exploration-measurement.mjs';
import {verificationKey} from './verification-identity.mjs';
import {inputObservationContext} from './public-input-basis.mjs';

export function reconnaissance(command) {
  const identity = commandIdentity(command);
  if (identity[0] !== 'literal') return false;
  const executable = identity[1], args = identity[2];
  if (executable.includes('/') && !/^\/(usr\/)?bin\//u.test(executable)) return false;
  const name = executable.split('/').at(-1);
  return ['pwd','ls','cat','head','tail','wc','stat','file','grep','rg','diff'].includes(name)
    && !args.some(x => /^--(?:pre|pre-glob|output)(?:=|$)/u.test(x));
}
export function executionDefect(row) {
  if (!row.complete || row.exitCode === 0) return null;
  const text = row.stdout + '\n' + row.stderr;
  if (/\b(SyntaxError|IndentationError|TabError)\b|syntax error near/iu.test(text)) return 'syntax';
  if (/unrecognized arguments|invalid option|unknown option|missing required argument/iu.test(text)) return 'argument';
  return null;
}
export class FullTask {
  constructor(config, state = null) {
    this.config = configuration(config);
    for(const [name,value] of Object.entries({fullContextChars:config.fullContextChars??24000,memoryReserveChars:config.memoryReserveChars??8000,monitorCooldown:config.monitorCooldown??8}))
      if(!Number.isSafeInteger(value)||value<1)throw new Error(`invalid ${name}`);
    if((config.fullContextChars??24000)<8000||(config.memoryReserveChars??8000)>(config.fullContextChars??24000)/2||(config.memoryReserveChars??8000)<2000)throw new Error('memory reserve must be 2000..half of structured panel budget');
    this.state = state ?? { version: 2, taskGoal: '', evidence: {}, evidenceNext: 1, scope:'unknown',dependencies:{}, visibleEvidence:[],visibleMemories:[],urgent:[],notices:[],
      local:null, monitor:null, monitorCalls:0,lastMonitor:0,observed:0,roleSerial:0,route:null,checkpoints:[],checkpointNext:1,regressions:{},pendingRollback:null,rollbacks:0,
      critic:{ rounds:0,decision:'not_reviewed',receipts:[] }, usage:{ requests:0,tools:0,inputTokens:0,outputTokens:0,roles:{} } };
    if (this.state.version !== 2) throw new Error('unsupported full task checkpoint');
    this.state.pendingEvidence??=[];this.state.retrievedEvidence??=[];
    this.state.monitorLanes??={periodic:0,anomaly:0};this.state.startedAt??=Date.now();
    if(!this.config.backtracking){this.state.pendingRollback=null;this.state.pendingSnapshots=[];}
    this.planner = new SemanticPlanner(this.config,this.state.semanticPlanner);
    this.state.semanticPlanner=this.planner.state;
    this.memory = new TaskMemory(this.state.memory,config.memoryCapacity);
    this.goals = new Subgoals(this.state.subgoals,this.config.workspace,()=>this.state.taskGoal,
      (basis,columns,values)=>inputObservationContext(basis,this.state,columns,values,this.config.workspace));
    this.context = new StructuredContext(this.state.structured);
    this.advisory = new Advisory(this.state.advisory,config);
    this.effects = new MemoryEffects(this.state.memoryEffects);
    this.jobs = new BackgroundJobs(this.state.backgroundJobs);
    this.clock = new RecoveryClock(this.state.recoveryClock,this.state.observed);
    this.subgoalController = new SubgoalController(this.state.subgoalController);
    this.completion = new CompletionLedger(this.state.completion);
    this.state.completion=this.completion.state;
    this.state.lastMonitorClock??=this.state.lastMonitor;
    // Old timestamps counted all tools (including metadata), unlike the new
    // clock. Start a bounded fresh cooldown only if an Advisor really ran.
    if(this.state.lastAdvisorClock===undefined&&(this.state.advisorCalls??0)>0)this.state.lastAdvisorClock=this.clock.state.steps;
  }
  snapshot() { return { ...this.state,memory:this.memory.state,subgoals:this.goals.state,structured:this.context.state,advisory:this.advisory.state,memoryEffects:this.effects.state,backgroundJobs:this.jobs.state,recoveryClock:this.clock.state,subgoalController:this.subgoalController.state }; }
  recoveryRejected(call,reason,kind='gate') {
    const row=this.clock.rejected(call,reason,this.state.scope,kind);
    if(row&&this.clock.state.consecutive>=3)this.advisory.queue('rejection_stall',
      'The harness has repeatedly rejected proposals without new environment observations. Diagnose the contract or missing premise; these R records are not executed failures. Suggest one useful native observation, not another cosmetic proposal.',this.clock.state.controls.slice(-3),this.state.scope);
    return row;
  }
  notice(reason) { this.state.notices.push(String(reason)); this.state.notices=this.state.notices.slice(-8); }
  targets() { return [...new Set([...this.memory.targets(),...this.goals.targets(),...Object.keys(this.state.artifacts??{})])]; }
  routeObligation(dependencies=this.state.dependencies) {
    const goal=this.goals.focusVersion();
    if(goal) return goal;
    // In tasks without a declared goal a single confirmed missing output
    // identifies a concrete, still-open obligation across route changes.
    const missing=(this.state.delivery?.requested_artifacts??[]).filter(name=>dependencies?.[name]==='missing');
    return missing.length===1?'missing:'+missing[0]:null;
  }
  trimEvidence() {
    this.completion.remember(this.state.evidence);
    // Archive hydration changes object insertion order, not event chronology.
    const ids=Object.keys(this.state.evidence).sort((a,b)=>Number(a.slice(1))-Number(b.slice(1)));
    for(const id of ids.slice(0,Math.max(0,ids.length-64)))delete this.state.evidence[id];
  }
  local(kind,error) { if (this.config.localCorrection&&!this.state.local) this.state.local={kind,error,remaining:3,instruction:'Keep the requirement; repair only the reported syntax/parameter defect.'}; }
  metadata(value) {
    const results = {};
    const update=value.subgoal_update, binding=value.verification_evidence;
    const sourceId=update?.verification?.arguments_from_evidence;
    if(sourceId!==undefined) {
      const source=this.state.evidence[sourceId];
      if(!source?.arguments || source.id!==sourceId||source.tool!=='bash'||source.executed!==true||source.complete!==true||
          source.nativeToolError||!Number.isSafeInteger(update.expected_revision)||sourceId!==binding?.evidence_id||binding.subgoal_id!==update.id||
          update.expected_revision!==this.goals.state.items[update.id]?.revision||
          Object.hasOwn(update.verification,'arguments')) {
        results.verification={ignored:'Use one complete Bash receipt for the same goal and binding, a current expected_revision and explicit stdout assertions. Supply either arguments or arguments_from_evidence.'};
        value={...value,subgoal_update:undefined,verification_evidence:undefined};
      } else {
        const {arguments_from_evidence,...verification}=update.verification;
        value={...value,subgoal_update:{...update,verification:{...verification,arguments:structuredClone(source.arguments)}}};
      }
    }
    if (value.subgoal_plan || value.subgoal_update || value.subgoal_id) {
      try { results.subgoals=this.goals.admit(value); }
      catch (e) { this.goals.state.notices=[e.message]; results.subgoals={ignored:e.message,known_goal_ids:Object.keys(this.goals.state.items),active:this.goals.state.active,instruction:'The rejected plan was not created. Use an existing G ID, or correct subgoal_plan before referencing a new ID. This metadata error does not block useful tools.'}; }
    }
    if (value.verification_evidence) {
      try {
        if (results.subgoals?.ignored || results.subgoals?.warnings?.some(w=>w.id===binding.subgoal_id)) throw new Error('Fix the rejected subgoal definition before binding evidence.');
        results.verification=this.goals.bindVerification(value.verification_evidence,this.state.evidence,this.state.dependencies);
        if(results.verification.passed)results.verification.goalProofs=this.goals.currentProofs(binding.evidence_id);
      } catch(e) {
        results.verification={ignored:e.message};
        const item=this.goals.state.items[binding.subgoal_id], row=this.state.evidence[binding.evidence_id];
        if(item&&row?.tool==='bash') {
          results.verification.current_revision=item.revision;
          results.verification.registered_command=item.definition.verification?.arguments?.command?.slice(0,320);
          results.verification.observed_command=row.command?.slice(0,320);
          results.verification.next_step='Run the registered check. If the observed command meets the goal, explicitly revise verification with arguments_from_evidence, its evidence ID, stdout_contains and a reason; bind that ID to the resulting revision.';
        }
      }
    }
    if (value.memory) {
      try { results.memory=this.memory.admit(value.memory,this.state.evidence,Object.keys(this.state.evidence),this.state.scope,this.state.dependencies); }
      catch (e) { results.memory={ignored:e.message}; }
    }
    if (value.context_update) {
      try { this.context.update(value.context_update,this.state.evidence); results.context='accepted'; }
      catch (e) { results.context={ignored:e.message}; }
    }
    return results;
  }
  reviewProposal(proposal) {
    if(proposal.memory_review===undefined)return;
    if(!proposal.memory_review||typeof proposal.memory_review!=='object'||!Array.isArray(proposal.memory_review.ids))throw new Error('optional memory_review needs an object and an ids array');
    this.memory.review(proposal.memory_review,this.state.visibleMemories);
    if (this.state.visibleMemories.length && !nonempty(proposal.strategy_adjustment)) throw new Error('give a concrete adjustment after memory review');
  }
  registerRouteProbe(value) {
    const route=this.planner.active();
    if(!route)return;
    delete route.probe;
    if(value==null)return;
    const args=value.arguments;
    if(!nonempty(args?.command)||args.run_in_background||!this.config.explorationEnabled)
      throw new Error('Optional route measurement requires a foreground Bash command.');
    const experiment=validateMeasurement(value.exploration);
    if(experiment.mode!=='metric')throw new Error('Use a named scalar metric and complementary predictions.');
    const ids=value.memory_ids??[];
    if(!Array.isArray(ids)||ids.some(id=>!route.memory_use?.some(m=>m.id===id&&['apply','recheck'].includes(m.decision))))
      throw new Error('Probe memory IDs must be among the memories applied or rechecked by this plan.');
    route.probe={arguments:structuredClone(args),experiment,memory_ids:[...new Set(ids)],revision:this.planner.state.revision,
      scope:this.state.scope,goal:this.goals.focusVersion()};
  }
  bindRouteProbe(call,policy,scope) {
    const route=this.planner.active(), probe=route?.probe;
    if(!probe||!call.callId||probe.revision!==this.planner.state.revision||!scope?.startsWith('sha256:')||
        probe.scope!==scope||probe.goal!==this.goals.focusVersion()||verificationKey(probe.arguments)!==verificationKey(call.arguments))return;
    if(!policy.state.inflight[call.callId]) {
      policy.admitExploration(call,{tool:'bash',arguments:call.arguments,exploration:probe.experiment},'route_probe');
      Object.assign(policy.state.inflight[call.callId],{route_id:route.id,memory_ids:probe.memory_ids});
    }
    delete route.probe;
  }
  deniedWithMemory(decision,call,scope,dependencies) {
    if(!scope?.startsWith('sha256:')||!/(?:repeat|unchanged)/u.test(decision.reason??''))return decision;
    const hits=this.memory.matchAction(call,scope,this.state.dependencies,Object.keys(dependencies))
      .filter(m=>m.commandKey===actionKey(call));
    if(!hits.length)return decision;
    const ids=hits.map(m=>m.id);
    this.effects.intervene(call,ids,scope,this.goals.focusVersion());
    return {...decision,memory_ids:ids,previous_proposal_executed:false};
  }
  before(call,policy,scope,commandDependencies={}) {
    const prelude=this.planner.before(call,scope,this.routeObligation(),policy.state.pending,
      {...this.state.dependencies,...commandDependencies});
    if(prelude){policy.state.pending=null;return this.deniedWithMemory(prelude,call,scope,commandDependencies);}
    policy.state.focus={goal:this.goals.state.active,targets:this.goals.view().focus?.targets??Object.keys(commandDependencies)};
    const s=this.state, nativeEdit=['edit','write'].includes(call.name), readonly=!nativeEdit&&this.config.reconnaissanceEnabled&&reconnaissance(call.arguments.command ?? ''), correcting=!nativeEdit&&this.config.localCorrection&&s.local?.remaining>0;
    const pending=policy.state.pending;
    // Urgent applicable blockers are shown even when generic keyword recall missed them.
    const hits=this.memory.matchAction(call,scope,s.dependencies,Object.keys(commandDependencies));
    if (hits.some(m => !s.visibleMemories.includes(m.id))) {
      s.urgent=hits.map(m=>m.id);
      this.notice('Applicable memory is available; review its conditions. A recalled claim alone is not an execution ban.');
    }
    if (pending?.tool===call.name && stable(pending.arguments)===stable(call.arguments)&&pending.memory_review!==undefined) {
      try {
        this.reviewProposal(pending);
      }
      catch(e) { this.notice(`Memory review unavailable: ${e.message}; no endorsement inferred.`);delete pending.memory_review; }
    }
    const bound=pending?.tool===call.name&&stable(pending.arguments)===stable(call.arguments);
    if(nativeEdit) {
      policy.state.pending=null;
      policy.admitExploration(call,bound?pending:null,'repair');
      this.effects.bind(call,bound?pending.memory_review:null,scope,hits.map(m=>m.id),this.goals.focusVersion());
      return {allowed:true,route:'native_memory_review',reason:policy.state.advisory?'advisory_mode':'native_repair_admitted'};
    }
    const followup=prefixComparisonFollowup(this,call,bound?pending:null) ?? scratchFollowup(this,call,scope);
    if(followup) {
      policy.state.pending=null;
      return followup;
    }
    // One retry needs both a bounded explicit plan and a newly observed receipt;
    // merely rewriting the explanation cannot manufacture changed conditions.
    // A range is reusable only while its real operand matches the original
    // receipt. Offer it once for this range/version, then allow a fresh read.
    const target=bound || policy.state.advisory ? null : rangeReadTarget(this.config.workspace,call.arguments);
    const version=commandDependencies[target];
    if(target && version?.startsWith('file:') && scope?.startsWith('sha256:')) {
      const key=actionKey(call),cacheKey=digest([key,target,version]);
      const offered=s.offeredRangeReads??[];
      if(!offered.includes(cacheKey)) {
        const row=Object.values(s.evidence).filter(r=>r.key===key).sort((a,b)=>Number(b.id.slice(1))-Number(a.id.slice(1)))[0];
        if(row?.clean && row.complete && row.executed && row.exitCode===0 && !row.jobStage &&
           row.before===scope && row.after===scope && row.dependenciesBefore?.[target]===version && row.dependenciesAfter?.[target]===version) {
          s.offeredRangeReads=[...offered,cacheKey].slice(-24);
          policy.state.pending=null;
          return {allowed:false,executed:false,reason:'unchanged_source_range',evidence_id:row.id,
            excerpt:row.stdout.slice(0,900),partial:row.stdout.length>900,
            instruction:'Use the prior range from kz_history or inspect a different range. Repeat this call if you need a fresh read.'};
        }
      }
    }
    const prior=[...policy.state.memories].reverse().find(r=>r.key===actionKey(call));
    const review=pending?.memory_review;
    const justifiedRetry=bound&&this.retrySupported(call,prior,pending,commandDependencies);
    const decision=policy.before(call,scope,{bypassExploration:readonly||correcting,dependencies:commandDependencies,reusable:literalFileRead(call.arguments.command??''),justifiedRetry});
    if (decision.allowed && correcting) s.local.remaining--;
    if(decision.allowed) {
      this.effects.bind(call,bound?review:null,scope,hits.map(m=>m.id),this.goals.focusVersion());
      this.bindRouteProbe(call,policy,scope);
    }
    return {...(decision.allowed?decision:this.deniedWithMemory(decision,call,scope,commandDependencies)),route:correcting?'local_correction':readonly?'reconnaissance':'contrastive'};
  }
  retrySupported(call,prior,pending,currentDependencies={}) {
    const review=pending.memory_review;
    if(!prior||review?.decision!=='justified_retry'||!nonempty(review.new_evidence)||!nonempty(review.hypothesis)||!Array.isArray(review.support))return false;
    const relevant=new Set(Object.keys(prior.dependencies??{}));
    return review.support.some(q=>{
      if(!q||typeof q!=='object'||Array.isArray(q)||!nonempty(q.evidence_id)||!nonempty(q.target)) {
        this.notice('Retry support ignored: each item needs evidence_id, target, field and an exact quote. No command was executed by this validation.');return false;
      }
      const row=this.state.evidence[q.evidence_id];
      const current=currentDependencies[q.target];
      return Array.isArray(pending.evidence_ids)&&pending.evidence_ids.includes(q.evidence_id)&&row?.complete&&!row.nativeToolError&&row.key!==actionKey(call)&&
        Number(row.id.slice(1))>Number(prior.id.slice(1))&&relevant.has(q.target)&&row.observedTargets?.includes(q.target)&&
        knownDependency(current)&&row.dependenciesBefore?.[q.target]===current&&row.dependenciesAfter?.[q.target]===current&&
        ['stdout','stderr'].includes(q.field)&&nonempty(q.quote)&&typeof row[q.field]==='string'&&row[q.field].includes(q.quote)&&!String(prior.observation??'').includes(q.quote);
    });
  }
  observe(call, observation, before, after, depsBefore, depsAfter, policy, rawRef) {
    if (!observation.executed) {
      this.planner.state.receiptWindow=null;
      return null;
    }
    const s=this.state, out=extractOutcome(call.arguments,observation), id=`E${s.evidenceNext++}`;
    const row={...out,id,tool:call.name,callId:call.callId,turn:call.turn??null,arguments:structuredClone(call.arguments),command:call.arguments.command,key:actionKey(call),before,after,dependenciesBefore:depsBefore,dependenciesAfter:depsAfter,observedTargets:Object.keys(call.commandDependencies??{}),rawRef};
    const identical=matchedForegroundReceipt(s.evidence['E'+(s.evidenceNext-2)],row);
    if(identical)row.identicalReceipt=identical;
    this.clock.execution(call);
    delete row.projection; // raw/projection remains in separate audit, not duplicated state
    const prior=Object.values(s.evidence).filter(x=>x.key===row.key).sort((a,b)=>Number(a.id.slice(1))-Number(b.id.slice(1))).at(-1);
    s.evidence[id]=row;s.scope=after;s.dependencies=depsAfter;
    if(row.jobStage&&row.jobStage!=='final') {
      this.planner.observe(row);
      this.trimEvidence();
      return {row,checks:[]}; // launches/polls are not repeated executions or completed memory effects
    }
    s.observed++;
    // A diagnostic may touch /tmp or an external service. Preserve its native
    // execution and only report the observed equality of its exit and streams.
    if (!row.jobStage && !call.callId?.startsWith('kz-critic-') && row.complete && prior?.complete &&
        prior.executed && !prior.jobStage && !prior.nativeToolError && !row.nativeToolError &&
        row.exitCode===0 && prior.exitCode===0 && before?.startsWith('sha256:') &&
        before===after && prior.before===before && prior.after===after &&
        row.rawHashes.stdout===prior.rawHashes?.stdout && row.rawHashes.stderr===prior.rawHashes?.stderr) {
      row.repeatedObservationCount=(prior.repeatedObservationCount??1)+1;
      if(row.repeatedObservationCount===2 || row.repeatedObservationCount%8===0) row.repeatedObservationOf=prior.id;
    }
    const goalContext=this.routeObligation(depsBefore);
    this.goals.sync(depsAfter);
    const checks=this.goals.observe(row);
    if(checks.some(check=>check.passed))row.goalProofs=this.goals.currentProofs(id);
    this.planner.observe(row,goalContext);
    observeDiagnostics(this,call,row);
    if(row.failureObserved||row.suspect)s.pendingEvidence.push(id);
    if(row.jobStage==='final'&&!row.complete&&!s.pendingEvidence.includes(id))s.pendingEvidence.push(id);
    const defect=executionDefect(row);
    policy.finishExploration(call,{...out,localDefect:!!defect},before,after,id,call.commandDependencies??{});
    this.advisory.observe(row,reconnaissance(row.command),defect);
    let localExempt=false;
    if(defect&&this.config.localCorrection) {
      if(s.local?.remaining===0)s.local=null;
      else {this.local(defect,(row.stderr||row.stdout).slice(0,600));localExempt=true;}
    }
    else if(out.complete) s.local=null;
    if(!localExempt&&!out.noMatch) {
      policy.state.next=Number(id.slice(1));
      // Failure text is expected in a genuine failed test, not evidence loss.
      // A contradictory exit-zero failure remains uncertain; native tool errors
      // and missing exit status never become executed-command anchors.
      policy.observe(call,{...out,complete:out.complete&&!out.nativeToolError&&(!out.suspect||out.failureObserved)},before,after,call.commandDependencies??{});
    }
    const repeated=prior?.complete && out.failureObserved && prior.exitCode===row.exitCode && prior.after===after && prior.rawHashes.stdout===row.rawHashes.stdout && prior.rawHashes.stderr===row.rawHashes.stderr;
    if(repeated||row.checkStatus==='public_check_passed') {
      const ids=repeated?[prior.id,id]:[id];
      const m={kind:repeated?'blocker':'finding',conclusion:repeated?'This exact command repeated the same observed failure; cause remains unknown.':'This explicit public pytest check passed; task success remains unverified.',
        condition:`Command: ${row.command}; observed dependencies only; external state unverified.`,targets:Object.keys(depsAfter).slice(0,4),
        next_step:repeated?'Recheck changed inputs or a discriminating retry condition.':'Re-run after related changes.',evidence_ids:ids,commandKey:row.key};
      try { this.memory.admit(m,s.evidence,ids,after,depsAfter,'observer'); } catch(e) { this.notice(e.message); }
    }
    for(const check of checks) {
      if(check.passed) s.regressions[check.id]=0;
      else if(row.complete&&row.exitCode!==0) {
        const healthy=s.checkpoints.filter(c=>c.goals.includes(check.id)&&c.scope!==after&&stable(c.definitions[check.id])===stable(check.definition)).at(-1);
        if(this.config.backtracking&&healthy&&after?.startsWith('sha256:')) {
          s.regressions[check.id]=(s.regressions[check.id]??0)+1;
          if(s.regressions[check.id]>=2&&s.rollbacks<2) s.pendingRollback=healthy.id;
        }
      }
    }
    this.effects.finish(call.callId,row);
    // Derived memory must inspect both receipts before the rolling cache can
    // evict the older one; otherwise E1 + E65 loses a genuine repeat lesson.
    this.trimEvidence();
    return {row,checks};
  }
  observeNative(call,observation,before,after,depsBefore,depsAfter,rawRef) {
    this.clock.execution(call);
    const s=this.state,id=`E${s.evidenceNext++}`;
    const row={...observation,id,tool:call.name,callId:call.callId,turn:call.turn??null,command:`${call.name} ${JSON.stringify(call.arguments)}`,key:actionKey(call),before,after,
      dependenciesBefore:depsBefore,dependenciesAfter:depsAfter,observedTargets:Object.keys(call.commandDependencies??{}),rawRef,category:['read','glob','grep'].includes(call.name)?'read':'generic',clean:false,checkStatus:'unknown',failureObserved:false,taskSuccess:null};
    const goalContext=this.routeObligation(depsBefore);
    s.evidence[id]=row;s.observed++;s.scope=after;s.dependencies=depsAfter;this.goals.sync(depsAfter);
    this.planner.observe(row,goalContext);
    if(row.nativeToolError)s.pendingEvidence.push(id);
    this.trimEvidence();
    // Reading a source file is evidence, not a successful shell check or causal memory.
    if(['read','glob','grep'].includes(call.name)&&observation.complete)this.advisory.observe(row,true,null);
    this.effects.finish(call.callId,row);return row;
  }
  monitorLane() {
    const s=this.state;
    const clock=Math.max(this.clock.state.steps,s.observed);
    if(!this.config.monitorEnabled||(!this.config.budgetDisabled&&s.monitorCalls>=12)||clock-s.lastMonitorClock<(this.config.monitorCooldown??8))return null;
    // No lifetime role quota or fictional budget percentage in unbounded runs.
    // Retain the original cooldown and event triggers; periodic review every 24 observations.
    if(this.config.budgetDisabled===true){
      if(this.clock.state.controls.filter(r=>r.clock>s.lastMonitorClock).length>=3||s.pendingEvidence.length||Object.values(s.evidence).slice(-3).some(r=>r.failureObserved||r.checkStatus==='public_check_passed'))return 'anomaly';
      return s.observed-s.lastMonitor>=24?'periodic':null;
    }
    const progress=Math.min(1,Math.max((s.usage.tools||s.observed)/(this.config.maxTools??600),(s.usage.requests??0)/(this.config.maxRequests??800),
      this.config.wallSeconds?(Date.now()-s.startedAt)/(this.config.wallSeconds*1000):0));
    const due=Array.from({length:6},(_,i)=>(i+.5)/6).filter(x=>progress>=x).length;
    if(s.monitorLanes.periodic<due)return 'periodic';
    if(s.monitorLanes.anomaly<6&&this.clock.state.controls.filter(r=>r.clock>s.lastMonitorClock).length>=3)return 'anomaly';
    const allowance=Math.min(6,1+Math.floor(progress*6));
    if(s.monitorLanes.anomaly<allowance&&(s.pendingEvidence.length||Object.values(s.evidence).slice(-3).some(r=>r.failureObserved||r.checkStatus==='public_check_passed')||s.observed-s.lastMonitor>=24))return 'anomaly';
    return null;
  }
  monitorDue() {return this.monitorLane()!==null;}
  monitorStarted() {const lane=this.monitorLane();if(!lane)return null;this.state.monitorLanes[lane]++;this.state.monitorCalls++;this.state.lastMonitor=this.state.observed;this.state.lastMonitorClock=Math.max(this.clock.state.steps,this.state.observed);return lane;}
  monitorPlateau() {
    const guard=this.planner.state.receiptGuard;
    if (!this.planner.enabled || !guard?.confirmed || guard.obligation!==this.routeObligation()) return null;
    const last=guard.ids.at(-1), sequence=Number(last.slice(1));
    if (sequence<=(this.state.lastPlateauReview??0)) return null;
    // Without a recorded goal, attribute the episode only while its final
    // receipt is still available in this task's rolling evidence buffer.
    if (!guard.obligation && !Object.hasOwn(this.state.evidence,last)) return null;
    if (guard.obligation && this.goals.currentProofs().some(p=>
      p.goal_id+'@'+p.revision===guard.obligation && Number(p.evidence_id.slice(1))>sequence)) return null;
    return {equal_receipts:guard.count, evidence_ids:[guard.ids[0],last], goal:guard.obligation,
      workspace_at_review:guard.scope?.startsWith('sha256:') && guard.scope===this.state.scope?'same':'changed_or_unknown',
      instruction:'These earlier measurements returned identical output. Name what the subsequent evidence actually tests, what remains unresolved, and one independent observation that could distinguish the alternatives. Keep local progress when justified.'};
  }
  acceptMonitor(review, supplied, controls={}, plateau=this.monitorPlateau()) {
    const s=this.state, ids=review.evidence_ids,controlIds=review.control_ids??[];
    if(!['progress','necessary_retry','stalled','uncertain'].includes(review.verdict)||!nonempty(review.reason)||!Array.isArray(ids)||!Array.isArray(controlIds)||ids.length+controlIds.length<(review.verdict==='stalled'?2:1)||ids.some(id=>!Object.hasOwn(supplied,id))||controlIds.some(id=>!/^R[1-9]\d*$/.test(id)||!Object.hasOwn(controls,id))||new Set([...ids,...controlIds]).size!==ids.length+controlIds.length) throw new Error('invalid monitor evidence/verdict');
    if(review.verdict==='stalled'&&!nonempty(review.next_check)) throw new Error('stalled verdict needs discriminating check');
    const window=this.planner.state.receiptWindow;
    const currentWindow=window?.family_count>=6 && window.scope===s.scope &&
      window.obligation===this.routeObligation() ? window.ids : [];
    const guard=this.planner.state.receiptGuard;
    const carriedWindow=plateau && guard?.ids.at(-1)===plateau.evidence_ids.at(-1)?guard.ids:[];
    if(review.verdict==='progress' && this.planner.enabled && !controlIds.length &&
        [currentWindow,carriedWindow].some(group=>ids.every(id=>group.includes(id))) &&
        ids.every(id=>supplied[id].checkStatus!=='public_check_passed') &&
        !this.goals.currentProofs().some(proof=>ids.includes(proof.evidence_id))) {
      review={...review,verdict:'uncertain',reported_verdict:'progress',
        reason:'The cited checks repeated the same output with no tracked workspace change. Progress on the open requirement still needs independent evidence.',
        next_check:review.next_check||'Measure a different observable for the current requirement.'};
    }
    if(plateau) {
      s.lastPlateauReview=Number(plateau.evidence_ids.at(-1).slice(1));
      review={...review,earlier_equal_receipts:plateau.evidence_ids,
        ...(review.verdict==='progress'?{progress_scope:'cited_observations_only'}:{})};
    }
    s.monitor={verdict:review.verdict,reason:review.reason,evidence_ids:ids,control_ids:controlIds,next_check:review.next_check,scope:s.scope,
      ...(review.reported_verdict?{reported_verdict:review.reported_verdict}:{}),
      ...(plateau?{earlier_equal_receipts:plateau.evidence_ids}:{}),
      ...(plateau && review.verdict==='progress'?{progress_scope:'cited_observations_only'}:{})};
    s.pendingEvidence=s.pendingEvidence.filter(id=>!supplied[id]);
    this.advisory.monitor({...review,evidence_ids:[...ids,...controlIds]},{...s.evidence,...controls},s.scope);
    // A malformed optional memory must not discard a valid stagnation alarm.
    if(!Array.isArray(review.memories)||review.memories.length>2) {this.notice('monitor memories rejected: at most two automatic memories');return review;}
    for(const original of review.memories) {
      try {
        const candidate=normalizeMemorySupport(original,supplied);
        if(candidate.support?.some(q=>!supplied[q.evidence_id]?.[q.field]?.includes(q.quote)))throw new Error('quote not in supplied monitor view');
        this.memory.admit(candidate,s.evidence,Object.keys(supplied),s.scope,s.dependencies,'monitor');
      }
      catch(e) { this.notice(`monitor memory rejected: ${e.message}`); }
    }
    return review;
  }
  panel(policy) { return buildContext(this,policy,this.config.fullContextChars??24000,this.config.memoryReserveChars??8000); }
}
