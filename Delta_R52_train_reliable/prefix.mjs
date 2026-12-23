/** Transport-level prefix reuse. DSH runs its real read tools in both arms.
 *  Only already settled, validated SSE responses can enter a tape.
 *  No upstream headers, request bodies or post-fork responses are copied. */
import {createHash} from 'node:crypto';
import {readFileSync, readdirSync, writeFileSync, renameSync} from 'node:fs';
import {join} from 'node:path';

const hash = value => createHash('sha256').update(typeof value==='string'?value:JSON.stringify(value)).digest('hex');
function check(ok, reason) { if(!ok)throw Error('prefix_'+reason); }
function coded(error) { return /^prefix_[a-z_]+$/.test(error?.message)?error.message:'prefix_invalid_data'; }
const read = path => JSON.parse(readFileSync(path,'utf8'));
function publish(directory,name,data) {
  const target=join(directory,name+'.json'),temp=target+'.tmp';
  writeFileSync(temp, JSON.stringify(data)+'\n',{flag:'wx',mode:0o600});
  renameSync(temp,target);
}

// Only the DSH listing form for the public task roots, without shell syntax,
// arbitrary paths, workdir overrides, async launch or executable selection.
function listing(args) {
  if(!args || typeof args.command!=='string' || !/^[a-zA-Z0-9./ \t-]+$/u.test(args.command) ||
      Object.keys(args).some(k=>!['command','description','timeout','timeoutMs','workdir','run_in_background'].includes(k)) ||
      ('description' in args && typeof args.description!=='string') ||
      ('timeout' in args && (!Number.isSafeInteger(args.timeout)||args.timeout<=0)) ||
      ('workdir' in args && args.workdir!=='/app') ||
      ('timeoutMs' in args && (!Number.isSafeInteger(args.timeoutMs)||args.timeoutMs<1||args.timeoutMs>7200000)) ||
      ('timeout' in args && 'timeoutMs' in args) ||
      ('run_in_background' in args && args.run_in_background!==false))return null;
  const [exe,...tokens]=args.command.trim().split(/[ \t]+/u);
  if(!['ls','/bin/ls','/usr/bin/ls'].includes(exe))return null;
  let long=false;
  for(const arg of tokens) {
    if(/^-[laA1]+$/u.test(arg))long ||= arg.includes('l');
    else if(!/^(?:\.|\/app|\/opt\/experiment|\/testbed)\/?$/u.test(arg))return null;
  }
  return {long};
}

// Applied before planner/solver consumption in both arms. Only complete DSH
// file groups may trade places. Keep every match, its whitespace and its file.
export function canonicalObservation(tool,command,stdout) {
  if(typeof stdout!=='string' || !stdout || /[\r\x00\x1b]/u.test(stdout))return stdout;
  if(tool==='glob') {
    // Only complete newline-separated, unique relative file names. No partial sets,
    // metadata, shell output or ambiguous paths are reordered.
    const eol=stdout.endsWith('\n')?'\n':'';
    const names=stdout.slice(0,stdout.length-eol.length).split('\n');
    if(names.length<2 || names.length!==new Set(names).size ||
       names.some(path=>!/^[-A-Za-z0-9_.+@]+(?:\/[-A-Za-z0-9_.+@]+)*$/u.test(path) ||
           path.split('/').some(p=>p==='.'||p==='..')))return stdout;
    return names.sort().join('\n')+eol;
  }
  if(tool==='grep') {
    const eol=stdout.endsWith('\n')?'\n':'';
    const [header,...groups]=stdout.slice(0,stdout.length-eol.length).split('\n\n');
    const total=/^Found ([1-9]\d*) matches$/u.exec(header);
    if(!total || groups.length<2 || /line truncated to \d+ chars/u.test(stdout))return stdout;
    const paths=new Set();
    let count=0;
    for(const group of groups) {
      const [file,...matches]=group.split('\n');
      if(!file.trim() || paths.has(file) || !matches.length ||
          !matches.every(line=>/^[ \t]*Line [1-9]\d*:/u.test(line)))return stdout;
      paths.add(file);
      count+=matches.length;
    }
    if(count!==Number(total[1]))return stdout;
    return [header,...groups.sort()].join('\n\n')+eol;
  }
  if(tool!=='bash'||!listing(typeof command==='string'?{command}:command)?.long)return stdout;
  // The isolated workdir and the task wrapper are recreated for each arm.
  // Keep permission bits, owners, sizes, names and all project file mtimes.
  return stdout.replace(/^([d-][rwxstST-]{9}[.+]? +\d+ +\S+ +\S+ +\d+ +)(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) +\d{1,2} +\d{2}:\d{2}( +(?:\.{1,2}|EVO_TASK\.md))$/gmu,
    '$1<workspace-time>$2');
}

// Inspect BOTH the SDK-visible done item and the terminal model receipt.
const tools=new Set(['read','glob','grep']);
function inspect(row,blocked) {
  const events=row.body.split(/\r?\n/).filter(s=>s.startsWith('data:')).map(s=>JSON.parse(s.slice(5)));
  const final=events.at(-1)?.response;
  check(events.at(-1)?.type==='response.completed' && final?.status==='completed' &&
      Array.isArray(final.output) && final.model===row.model,'terminal');
  const terminalCalls=final.output.filter(item=>item.type==='function_call');
  const calls=[];
  for(const event of events) {
    const item=event.item;
    check(!event.type.includes('tool_call') && !event.type.includes('function_call_arguments') &&
        (!item||['message','reasoning','function_call'].includes(item.type)), 'unsafe_event');
    if(item?.type!=='function_call')continue;
    // R5.2 verifies the one-call case when the relay compacts reasoning
    // items in completed.output. Never reindex parallel calls.
    const match=terminalCalls.length===1?terminalCalls[0]:final.output[event.output_index];
    check(event.type==='response.output_item.done' && row.role==='solver' &&
          !item.namespace && item.call_id && item.id &&
          ['type','id','call_id','name','namespace'].every(k=>match?.[k]===item[k]),'unsafe_tool');
    const args=JSON.parse(item.arguments);
    check(args && typeof args==='object' && !Array.isArray(args) &&
          hash(args)===hash(JSON.parse(match.arguments)), 'tool_args');
    // A denied proposal is part of the solver history. A permitted shell
    // call must also match the strict foreground listing grammar above.
    const denied=item.name==='bash' && typeof args.command==='string' &&
      blocked({name:item.name,arguments:args});
    check(tools.has(item.name)||denied||(item.name==='bash'&&listing(args)),'unsafe_tool');
    calls.push({id:item.id,call_id:item.call_id,name:item.name,denied,command:args.command});
  }
  check(final.output.every(item=>['message','reasoning','function_call'].includes(item.type)) &&
        terminalCalls.length===calls.length && new Set(calls.map(c=>c.call_id)).size===calls.length,'tool_slots');
  return calls;
}

function journal(directory) {
  const dir=join(directory,'kz'),names=readdirSync(dir).filter(f=>f.endsWith('.jsonl'));
  check(names.length===1,'session');
  const path=join(dir,names[0]);
  const events=readFileSync(path,'utf8').trim().split(/\r?\n/).map(s=>JSON.parse(s));
  const snapshot=read(path.slice(0,-1));
  check(snapshot.session && events.every(e=>e.session===snapshot.session),'journal_session');
  const {full}=snapshot;
  const rows=name=>events.filter(e=>e.event===name);
  const one=name=>{
    const entries=rows(name);
    check(entries.length===1,'event_'+name);
    return entries[0];
  };
  const instruction=one('canonical_task_bound').instruction;
  check(instruction?.sha256 && instruction.sha256===hash(full.taskGoal) &&
        full.taskInstruction?.sha256===instruction.sha256,'instruction');
  check(/^sha256:[a-f0-9]{64}$/.test(full.scope),'workspace');
  return {events,snapshot,full,rows,one,task_sha256:instruction.sha256};
}

// Compare checkpoint state + independently written journal receipts. The optional
// branch message, session/host sequence, timings and provider latency can differ.
function forkState(log,tape,blocked) {
  const {full,snapshot,events,rows,one,task_sha256}=log;
  const planner=full.semanticPlanner;
  const accepted=one('semantic_plan_accepted'),selected=one('semantic_route_selected');
  const decision=one('train_decision');
  const rivals=planner.routes.filter(r=>r.status==='ready'&&r.id!==planner.active).map(r=>r.id);
  check(decision.route===planner.active && decision.revision===1 &&
        decision.state===(rivals.length?'rival':'solo') && hash(decision.rivals)===hash(rivals) &&
        ['native','deepen','contrast'].includes(decision.action),'decision');
  check(one('semantic_planner_started').trigger?.kind==='initial' && planner?.revision===1 &&
        planner.phase==='solving' && planner.active && planner.calls===1 &&
        accepted.active===planner.active && accepted.revision===1 &&
        selected.from===null && selected.to===planner.active && selected.source==='planner' &&
        planner.routes.some(r=>r.id===planner.active&&r.status==='active'&&!r.executions),'first_route');
  check(!planner.pending && !Object.keys(planner.bindings).length && !snapshot.state.pending &&
        !full.pendingRollback && !full.pendingSnapshots?.length && !rows('background_job_evidence').length &&
        !rows('semantic_route_action').length,'pending');
  const start=rows('request_admitted'),end=rows('request_completed');
  check(start.length===tape.length+1 && end.length===tape.length && start.at(-1).role==='solver' &&
        events.indexOf(accepted)<events.indexOf(decision) && events.indexOf(decision)<events.indexOf(start.at(-1)) &&
        tape.every((row,i)=>row.role===start[i].role&&row.role===end[i].role&&end[i].completed===true &&
          events.indexOf(start[i])<events.indexOf(end[i]) && events.indexOf(end[i])<events.indexOf(start[i+1])),'request_sequence');
  const offered=tape.flatMap(row=>inspect(row,blocked));
  const calls=offered.filter(c=>!c.denied);
  const refused=rows('tool_not_executed');
  const denials=offered.filter(c=>c.denied).map(c=>{
    const id=c.call_id+'|'+c.id;
    const reject=refused.find(r=>r.callId===id);
    const denial=reject&&JSON.parse(reject.error.message);
    check(denial?.executed===false&&denial.allowed===false&&
      denial.reason==='semantic_reconnaissance_required'&&
      events.indexOf(reject)<events.indexOf(start.at(-2))&&
      !rows('tool_admitted').some(r=>r.callId===id),'denial_binding');
    return {id,decision:hash(denial)};
  });
  check(denials.length===refused.length&&new Set(offered.map(c=>c.call_id)).size===offered.length,'denial_count');
  const admitted=rows('tool_admitted'),finished=rows('outcome');
  check(calls.length && admitted.length===calls.length && finished.length===calls.length &&
        new Set(calls.map(c=>c.call_id)).size===calls.length &&
        new Set(admitted.map(a=>a.callId)).size===calls.length &&
        Object.keys(full.evidence).length===calls.length && full.observed===calls.length &&
        full.usage.tools===calls.length,'tool_count');
  const observations=finished.map(out=>{
    const e=out.evidence;
    const a=admitted.find(t=>t.callId===out.callId);
    const call=calls.find(c=>c.call_id===out.callId || c.call_id+'|'+c.id===out.callId);
    check(call && a && a.name===call.name && e?.tool===call.name && e.callId===a.callId &&
          events.indexOf(a)<events.indexOf(out) && events.indexOf(out)<events.indexOf(start.at(-2)) &&
          e.executed===true && e.before===full.scope && e.after===full.scope &&
          full.evidence[e.id]?.callId===a.callId && e.command && e.key && typeof e.stdout==='string','tool_binding');
    if(call.name==='bash')check(e.command===call.command && e.complete===true &&
        e.exitCode===0 && !e.nativeToolError && !e.jobStage && !e.signal && !e.timedOut &&
        !e.aborted && !e.stopped && !e.stderr,'listing_receipt');
    const stdout=e.complete&&!e.nativeToolError?canonicalObservation(e.tool,e.command,e.stdout):e.stdout;
    return {id:e.id,call_id:call.call_id,tool:e.tool,key:e.key,command_sha256:hash(e.command),
      complete:e.complete,error:e.nativeToolError,stdout_sha256:hash(stdout),stderr_sha256:hash(e.stderr),
      dependencies_sha256:hash([e.dependenciesBefore,e.dependenciesAfter])};
  });
  check(new Set(observations.map(o=>o.call_id)).size===calls.length,'duplicate_outcome');
  return {task_sha256,scope:full.scope,active:planner.active,revision:planner.revision,
    routes_sha256:hash([planner.taskModel,planner.routes,planner.history,planner.reconnaissance]),
    decision_state:decision.state,rivals,route:full.route,observations,denials,tools:observations.length,pending:false};
}

function validate(data,config,blocked) {
  const {tape,logical_count,state}=data;
  check(data.version===1 && data.arm==='parent' && data.task===config.task &&
    data.experiment===config.experiment && data.prefix_sha256===hash(tape) &&
    data.state_sha256===hash(state) && data.elapsed_ms===data.finished_ms-data.started_ms &&
    data.elapsed_ms>=0 && logical_count===tape.length && logical_count>=2,'identity');
  for(const [i,row] of tape.entries()) {
    check(row.number===i+1 && row.role===(i===logical_count-1?'semantic_planner':'solver') &&
          row.started_ms>=(tape[i-1]?.finished_ms??data.started_ms) &&
          row.finished_ms>=row.started_ms && row.finished_ms<=data.finished_ms,'order');
    inspect(row,blocked);
  }
}

export function wrapPrefix(config,guard,gptRequestScope,{tapePath='/opt/prefix/tape.json',blocked:denied=()=>false}={}) {
  const {directory,experiment,task,arm}=config;
  check(arm==='parent'||arm==='child','arm');
  const tape=[];
  let data, released=false, blocked=false, busy=false, cursor=0;
  const identity={version:1,experiment,task,arm};
  function fail(error) {
    blocked=true;
    const info={...identity,kind:'prefix_replication',reason:coded(error),time:Date.now()/1000,replayed:cursor};
    publish(directory,'provider-stop',info);
    publish(directory,'prefix-error',info);
    throw Error(info.reason);
  }
  function skip(error) {
    released=true;
    publish(directory,'prefix-skip',{...identity,reason:coded(error),time:Date.now()/1000});
  }
  return async function request(input,init) {
    if(blocked)throw Error('prefix_blocked');
    if(released)return guard(input,init);
    if(busy)return fail(Error('prefix_concurrent'));
    const scope=gptRequestScope.getStore();
    if(arm==='child') {
      try {
        if(!data) {
          data=read(tapePath);
          validate(data,config,denied);
        }
        const {role,number}=scope;
        const log=journal(directory);
        check(log.task_sha256===data.state.task_sha256 && log.full.scope===data.state.scope,'initial_state');
        check(number===cursor+1 && log.rows('request_admitted').length===number &&
              log.rows('request_admitted').at(-1).role===role,'scope');
        if(cursor<data.logical_count) {
          const row=data.tape[cursor];
          check(row.role===role && row.model===JSON.parse(init.body).model,'role_model');
          for(const c of inspect(row,denied).filter(x=>x.denied)) {
            check(log.full.semanticPlanner?.phase==='reconnaissance' &&
              data.state.denials.some(x=>x.id===c.call_id+'|'+c.id),'expected_rejection');
          }
          cursor++;
          return new Response(row.body,{headers:{'content-type':'text/event-stream'}});
        }
        check(role==='solver' && JSON.parse(init.body).model===data.tape.at(-1).model,'boundary');
        const state=forkState(log,data.tape,denied);
        check(hash(state)===data.state_sha256,'state_mismatch');
        publish(directory,'prefix-proof',{...identity,verified:true,logical_count:cursor,first_paid_logical:number,
          prefix_sha256:data.prefix_sha256,state_sha256:data.state_sha256,state,verified_ms:Date.now()});
        released=true;
      } catch(error) { return fail(error); }
      return guard(input,init);
    }
    if(tape.at(-1)?.role==='semantic_planner') {
      try {
        check(scope?.role==='solver'&&scope.number===tape.length+1,'boundary');
        const state=forkState(journal(directory),tape,denied);
        const started_ms=tape[0].started_ms,finished_ms=Date.now();
        const record={...identity,logical_count:tape.length,started_ms,finished_ms,
          elapsed_ms:finished_ms-started_ms,prefix_sha256:hash(tape),state_sha256:hash(state),state,tape};
        validate(record,config,denied);
        publish(directory,'tape',record);
        released=true;
      } catch(error) { skip(error); }
      return guard(input,init);
    }
    const started_ms=Date.now();
    busy=true;
    try {
      const response=await guard(input,init);
      try {
        check(scope?.number===tape.length+1 && ['solver','semantic_planner'].includes(scope.role),'scope');
        const body=await response.clone().text();
        const row={role:scope.role,number:scope.number,model:JSON.parse(init.body).model,started_ms,finished_ms:Date.now(),body};
        inspect(row,denied);
        tape.push(row);
      } catch(error) { skip(error); }
      return response;
    } finally { busy=false; }
  };
}
