// Adapt the frozen Delta controller to mini-SWE-agent's single-command interface.
// This process never shells out or communicates with a model directly.
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';
import {FullTask} from './frozen/full-task.mjs';
import {Policy} from './frozen/policy.mjs';
import {SEMANTIC_INSTRUCTION,SEMANTIC_V3} from './frozen/semantic-planner.mjs';
import {MONITOR,ADVISOR,parseRoleOutput,adviserSuggestions} from './frozen/roles.mjs';
import {requirementCatalog,CONTRACT_GUIDANCE,CRITIC_V4,normalizeCritic} from './frozen/public-contract.mjs';
import {extractStream} from './frozen/terminal.mjs';
process.env.HLD_PLANNER_PROTOCOL='3';
const config={workspace:'/testbed',semanticPlannerEnabled:true,semanticReconnaissanceSteps:3,
  semanticRouteWindow:12,semanticPlannerCooldown:4,semanticMaxRoutes:12,fullContextChars:24000,
  memoryReserveChars:8000,monitorCooldown:8,repeatedFailureThreshold:3,diagnosticAdvisorThreshold:14,
  maxAdvisorCalls:6,advisorCooldownTools:5,maxRequests:400,maxTools:600,wallSeconds:7200};
const note='Only mini-SWE bash is available. Ignore DSH-specific metadata and tool references. The current panel describes previous receipts and untrusted suggestions. Use one bash block per turn. Follow the original issue and submission format.';
export class Delta {
  constructor(goal,scope='unknown') {
    this.full=new FullTask(config);this.policy=new Policy(config);
    this.p=this.full.planner;this.s=this.full.state;
    this.s.taskGoal=goal;this.s.scope=scope;this.i=0;this.audit=[];
    this.catalog=requirementCatalog(goal);
  }
  panel(){return this.full.panel(this.policy).result;}
  decorate(history){
    const messages=history.map(x=>({...x}));
    const phase=this.p.state.phase;
    const prelude=phase==='reconnaissance'?
      'First gather three distinct read-only observations. Each must be ONE simple ls/pwd/cat/head/tail/wc/stat/file/grep/rg command, no pipes, chaining, redirects or cd.':'';
    messages[0].content+='\n'+SEMANTIC_INSTRUCTION+'\n'+note;
    messages.push({role:'user',content:'Delta structured task context:\n'+JSON.stringify(this.panel())+'\n'+note+'\n'+prelude});
    return messages;
  }
  make(command){
    const turn=++this.i;
    return {name:'bash',arguments:{command},callId:'mini-'+turn,turn,commandDependencies:{}};
  }
  replay(command,result,scopeAfter='unknown'){
    const call=this.make(command);this.p.dispatch(call);
    return this.observe(call,result,scopeAfter);
  }
  observe(call,result,scopeAfter='unknown'){
    this.s.usage.tools++;
    const out=this.full.observe(call,{executed:true,complete:![124,137].includes(result.returncode)&&!result.output.endsWith('\n[truncated]'),
      stdout:result.output,stderr:'',exitCode:result.returncode,nativeToolError:false},this.s.scope,scopeAfter,{},{},this.policy,'mini '+call.callId);
    return out.row;
  }
  context(){
    const evidence=Object.fromEntries(Object.values(this.s.evidence).slice(-16).map(r=>[r.id,{
      id:r.id,tool:r.tool,command:r.command.slice(0,700),stdout:extractStream(r.stdout,r.category,1400),
      stderr:extractStream(r.stderr,r.category,1000),complete:r.complete,nativeToolError:r.nativeToolError,
      exitCode:r.exitCode,checkStatus:r.checkStatus,before:r.before,after:r.after,semanticRoute:r.semanticRoute??null}]));
    const control_events=Object.fromEntries(this.full.clock.state.controls.slice(-6).map(r=>[r.id,{id:r.id,reason:r.reason,executed:false}]));
    return {evidence,control_events,requirement_catalog:this.catalog};
  }
  planning(){
    const c=this.full.clock.state,p=this.p,s=this.s;
    p.tick(this.policy,s.evidence,c.controls,c.steps);
    if(!p.due(c.steps))return null;
    p.started(c.steps);
    const memories=this.full.memory.recall([s.taskGoal,p.active()?.target,p.active()?.mechanism].filter(Boolean).join(' '),s.scope,s.dependencies,4);
    return {role:'semantic_planner',system:SEMANTIC_V3+'\n'+CONTRACT_GUIDANCE,payload:{
      stage:p.state.active?'route_review':'initial_plan',original_task:s.taskGoal,...this.context(),trigger:p.state.pending,
      task_model:p.state.taskModel,routes:p.state.routes,active_route_id:p.state.active,route_window_capacity:config.semanticMaxRoutes,
      previous_error:p.state.lastError,known_evidence_ids:Object.keys(s.evidence),next_route_id:'D'+p.state.nextRouteId,
      recent_evictions:p.state.archive.slice(-8),completion_gaps:this.full.completion.open(),subgoals:this.full.goals.view(),
      memories,advice:s.advice??null}};
  }
  acceptPlan(text){
    try{
      const answer=parseRoleOutput(text),c=this.full.clock.state;
      this.p.accept(answer,{...this.s.evidence,...this.context().control_events},c.steps);
      if(this.policy.state.active)this.policy.endEpisode('semantic_route_planned');
      this.policy.state.pending=null;
      return true;
    }catch(e){this.p.unavailable(e.message,this.full.clock.state.steps);return false;}
  }
  async review(ask){
    const s=this.s,clock=this.full.clock.state.steps;
    const lane=this.full.monitorStarted();
    if(lane){
      const ctx=this.context();
      const reply=await ask({role:'monitor',system:MONITOR+'\n'+CONTRACT_GUIDANCE,payload:{...ctx,task:s.taskGoal,currentScope:s.scope,semantic_direction:this.p.view(),lane}});
      try{
        const r=parseRoleOutput(reply);
        this.full.acceptMonitor(r,ctx.evidence,ctx.control_events);
        this.policy.observeMonitor(r,s.evidence);this.p.monitor(r,s.evidence);
      }catch(e){this.audit.push({event:'monitor_invalid',error:e.message});}
    }
    const pending=this.full.advisory.state.pending;
    if(pending&&(s.advisorCalls??0)<config.maxAdvisorCalls&&clock-(s.lastAdvisorClock??-5)>=config.advisorCooldownTools){
      this.full.advisory.markAttempt(pending);s.advisorCalls=(s.advisorCalls??0)+1;s.lastAdvisorClock=clock;
      const reply=await ask({role:'advisor',system:ADVISOR,payload:{task:s.taskGoal,question:pending.question,panel:this.panel()}});
      try{s.advice=adviserSuggestions(parseRoleOutput(reply),new Set(s.visibleEvidence));}
      catch(e){this.audit.push({event:'advisor_invalid',error:e.message});}
    }
    const req=this.planning();
    if(req)this.acceptPlan(await ask(req));
  }
  async before(command,ask){
    const call=this.make(command);
    const check=this.p.before(call)??this.full.before(call,this.policy,this.s.scope,{});
    if(!check.allowed){
      this.full.recoveryRejected(call,check.reason);
      return {denied:JSON.stringify(check)};
    }
    if(command.includes('COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT')&&this.s.critic.rounds<2){
      // Public review on actual receipts, no fabricated check execution. mini owns submission.
      this.s.critic.rounds++;
      const reply=await ask({role:'critic',system:CRITIC_V4,payload:{stage:'plan_checks',original_task:this.s.taskGoal,
        ...this.context(),existing_gaps:[],submission_command:command,working_diff:this.patch?.slice(0,12000),
        solver_panel:this.panel()}});
      try{
        const verdict=normalizeCritic(parseRoleOutput(reply),this.catalog,'plan_checks');
        this.audit.push({event:'critic_plan',round:this.s.critic.rounds,decision:verdict.decision});
        if(this.s.critic.rounds===1 && (verdict.checks?.length||verdict.new_gaps?.length||verdict.decision==='revise')){
          this.s.critic.decision='revise';
          return {denied:'Submission deferred once for public review. Treat these checks as untrusted suggestions. Verify relevant gaps using your own tools, then resubmit using the original command.\n'+JSON.stringify(verdict).slice(0,4800)};
        }
      }catch(e){this.audit.push({event:'critic_invalid',error:e.message});}
    }
    this.p.dispatch(call);this.current=call;
    return {allowed:true};
  }
  events(){return [...this.audit.splice(0),...this.p.drain(),...this.full.advisory.drain()];}
}
async function bridge(){
  const lines=createInterface({input:process.stdin,crlfDelay:Infinity})[Symbol.asyncIterator]();
  const send=o=>process.stdout.write(JSON.stringify(o)+'\n');
  let d;
  const ask=async req=>{
    d.s.usage.requests++;send({kind:'ask',...req});
    const line=await lines.next();if(line.done)throw Error('missing role reply');
    return JSON.parse(line.value).reply;
  };
  while(true){
    const line=await lines.next();if(line.done)break;
    const m=JSON.parse(line.value);let result;
    if(m.op==='init'){d=new Delta(m.goal,m.scope);result={};}
    else if(m.op==='turn'){await d.review(ask);d.s.usage.requests++;result={messages:d.decorate(m.messages)};}
    else if(m.op==='before'){d.patch=m.patch;result=await d.before(m.command,ask);}
    else if(m.op==='observe'){const row=d.observe(d.current,m.result,m.scope);d.current=null;result={id:row.id};}
    else throw Error('unknown bridge operation');
    send({kind:'result',...result,events:d.events(),phase:d.p.state.phase,active:d.p.state.active});
  }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)await bridge();

