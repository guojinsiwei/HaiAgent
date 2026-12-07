// Task-local repetition control. A refusal reuses evidence, never fabricates an
// execution or correctness claim. State belongs to Policy's existing checkpoint.
import {createHash} from 'node:crypto';
const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
const known=x=>typeof x==='string'&&x.startsWith('sha256:');
const clip=x=>String(x??'').slice(0,1200);

// Narrow static proof for a common probe mistake: increasing a slice beyond a
// list built by exactly one append in a literal range loop changes no inputs.
// Reject aliases, other uses/mutations, nested control flow and dynamic Python.
function boundedSlices(source) {
  if(/\b(?:exec|eval|globals|locals|setattr)\s*\(|\b(?:range|builtins)\s*=|import\s*\*/u.test(source))return source;
  for(const match of source.matchAll(/^([A-Za-z_]\w*)\s*=\s*\[\]\s*\nfor\s+\w+\s+in\s+range\((\d+)\):\s*\n((?:[ \t]+[^\n]*(?:\n|$))+)/gmu)) {
    const [whole,name,countText,body]=match,count=Number(countText);
    if(!count||/\b(?:if|for|while|break|continue|return|yield|try|raise)\b/u.test(body))continue;
    const mentions=[...source.matchAll(new RegExp('\\b'+name+'\\b','gu'))];
    const allowed=new RegExp('^'+name+'(?:\\s*=\\s*\\[\\]|\\.append\\(|\\[:\\d+\\])','u');
    if(mentions.some(m=>!allowed.test(source.slice(m.index))))continue;
    if((source.match(new RegExp('\\b'+name+'\\.append\\(','gu'))??[]).length!==1||
       (source.match(new RegExp('^'+name+'\\s*=','gmu'))??[]).length!==1)continue;
    source=source.replace(new RegExp('\\b'+name+'\\[:(\\d+)\\]','gu'),(text,n)=>Number(n)>=count?`${name}[:${count}]`:text);
  }
  return source;
}

export function dynamicObservation(command='') {
  return /\b(?:curl|wget|ping|ssh|git|pip|npm|apt|docker|kubectl|systemctl|journalctl|ps|pgrep|sleep|tail|date|printenv)\b|\b(?:urllib|requests|httpx|socket|fetch|random|secrets|urandom|subprocess|multiprocessing)\b|\/(?:proc|dev)\//u.test(command);
}
const liveQuery=command=>/\b(?:curl|wget|git|urllib|requests|httpx|socket|fetch)\b/u.test(command);

export function observationIdentity(call) {
  const command=call.arguments?.command??'';
  // Only the filename of a script created and executed in this one shell
  // command is normalized. Script contents, flags, paths and literals remain.
  const script=command.match(/^(.*?\bcat\s*>\s*)([\w./-]+\d+\.py)(\s*<<['"]?(\w+)['"]?\s*\n)([\s\S]*?)\n\4\s*\n([\s\S]+)$/u);
  let identity=command;
  if(script&&!/__file__|sys\.argv|argv\[|compile\(|exec\(/u.test(script[5])) {
    const escaped=script[2].replace(/[.*+?^${}()|[\]\\]/gu,'\\$&');
    const runner=new RegExp('\\bpython[\\d.]*\\s+(?:-u\\s+)?'+escaped+'(?=\\s|;|$)','u');
    if(runner.test(script[6])) identity=script[1]+'<probe.py>'+script[3]+boundedSlices(script[5])+'\n'+script[4]+'\n'+script[6].replace(runner,x=>x.replace(script[2],'<probe.py>'));
  }
  return hash([call.name,identity,call.arguments?.workdir??'.',call.arguments?.run_in_background??false]);
}

function resultIdentity(out) {
  // Elapsed-time display is telemetry, not a new solution. Retain all other
  // numbers, including metrics; explicit metric experiments bypass this guard.
  const display=s=>String(s??'').replace(/\b\d+\.\d+s(?=\s|$)/gu,'<elapsed>s');
  return hash([out.exitCode,display(out.stdout),display(out.stderr)]);
}

export class ObservationGuard {
  constructor(state={}) {this.state=state;state.rows??=[];state.clock??=0;}
  intervene(call) {
    // Execution admission is sufficient to reconsider a live query; merely
    // reading a file or changing route metadata cannot reset the backoff.
    if(['edit','write'].includes(call.name)||call.name==='bash'&&call.arguments?.run_in_background)this.state.clock++;
  }
  observe(call,out,before,after,id) {
    if(call.name!=='bash'||!out.executed||!out.complete||out.nativeToolError||out.timedOut||out.aborted||out.blocked||
      out.jobStage||call.arguments?.run_in_background||!Number.isInteger(out.exitCode))return;
    const key=observationIdentity(call),signature=resultIdentity(out),dynamic=dynamicObservation(call.arguments?.command);
    this.state.clock++;
    let row=this.state.rows.find(r=>r.key===key);
    const stable=known(before)&&before===after;
    const same=row&&row.scope===after&&stable&&row.signature===signature;
    if(!row){row={key};this.state.rows.push(row);}
    const dynamicRun=dynamic&&row.dynamic&&row.lastClock===this.state.clock-1;
    Object.assign(row,{scope:stable?after:null,signature,dynamic,count:same?row.count+1:1,
      outputCount:row.signature===signature?(row.outputCount??1)+1:1,
      dynamicCount:dynamicRun?(row.dynamicCount??1)+1:1,
      ids:[...(same||dynamicRun?row.ids??[]:[]),id].slice(-3),lastClock:this.state.clock,lastAt:Date.now(),
      result:clip(out.stdout||out.stderr),command:clip(call.arguments?.command)});
    this.state.rows=this.state.rows.filter(r=>r!==row).concat(row).slice(-128);
  }
  stalled(evidence) {
    const keys=new Set(evidence.filter(Boolean).map(r=>observationIdentity({name:r.tool??'bash',arguments:r.arguments??{command:r.command}})));
    for(const r of this.state.rows)if(keys.has(r.key)){r.stalled=true;r.stalledAt=this.state.clock;}
  }
  before(call,scope,{justifiedRetry=false,metric=false}={}) {
    if(call.name!=='bash'||call.arguments?.run_in_background||justifiedRetry||metric)return null;
    const r=this.state.rows.find(r=>r.key===observationIdentity(call));
    if(!r)return null;
    const fixed=!r.dynamic&&known(scope)&&scope===r.scope&&r.count>=3;
    // Live services may recover. Refuse only an immediate repeated query after
    // three attempts (or supported stagnation); allow a bounded refresh later.
    const live=r.dynamic&&liveQuery(call.arguments?.command??'')&&r.lastClock===this.state.clock&&
      (r.dynamicCount>=3&&r.outputCount>=3||r.stalled&&r.stalledAt===this.state.clock)&&Date.now()-r.lastAt<60000;
    if(!fixed&&!live)return null;
    return {allowed:false,executed:false,reason:live?'repeated_external_query_needs_new_evidence':'repeated_observation_without_progress',
      evidence:{evidence_ids:r.ids,result:r.result,workspace_verified:fixed,external_state_verified:false},
      instruction:live?'This same live query has already been tried. Change the query/source or inspect the blocker; a fresh retry is allowed after 60 seconds. Background-job polling remains available.':
        'The same complete observation has already returned three times at this workspace state. Use the cited receipt; change the inspected input, hypothesis or deliverable. An evidence-linked retry remains available. The task continues.'};
  }
}
