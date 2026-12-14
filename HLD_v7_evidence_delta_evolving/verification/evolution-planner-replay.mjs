// Same archived Planner request in both arms. Only the model runs.
// Returned actions are checked against the original planner protocol.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {readTrainingRun} from '../evolution/cli.mjs';
import {configuration} from '../src/policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {loadRoutePolicy,selectRouteHint} from '../src/route-evolution.mjs';

const here = new URL('./',import.meta.url);
const manifest = JSON.parse(readFileSync(new URL('historical-replay.json',here),'utf8'));
const policy = loadRoutePolicy(new URL('example/candidate-c1a8b5fd0eb405210680cfa1937aca307745acc4b280081c67e105c504de355b.json',here));
const output = process.argv[2];
const contextLimit = Number(process.argv[3] ?? 16384);
const maxOutput = Number(process.argv[4] ?? 800);
if (!output) throw new Error('Provide an output JSON file');
const model = 'qwen2.5-coder:3b';
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const eligible = [];
for (const entry of manifest.runs) {
  assert.ok(!policy.excludedTaskIds.includes(entry.taskId));
  const run = readTrainingRun(entry,fileURLToPath(here));
  const evidence = Object.create(null);
  for (const event of run.events) {
    if (event.event === 'outcome' && event.evidence?.id) evidence[event.evidence.id] = event.evidence;
    if (event.event !== 'role_request' || event.role !== 'semantic_planner') continue;
    const p = event.payload;
    if (!p?.routes || !event.system.includes('existing_evaluations')) continue;
    const hint = selectRouteHint(policy,{trigger:p.trigger,evidence,routes:p.routes});
    if (hint) eligible.push({taskId:entry.taskId,journal:run.journalSha256,seq:event.commitSeq,system:event.system,p,hint});
  }
}
// The first, middle, and final eligible points are fixed before any model runs.
const picked = [eligible[0],eligible[Math.floor(eligible.length/2)],eligible.at(-1)];
assert.ok(eligible.length >= 3,'Expected three distinct real checkpoints');
const results = [];
process.env.HLD_PLANNER_PROTOCOL = '3';
for (const [index,{taskId,journal,seq,system,p,hint}] of picked.entries()) {
  for (const arm of index % 2 ? ['evolution','baseline'] : ['baseline','evolution']) {
    const {stage,original_task,trigger,task_model,...rest} = p;
    const payload = arm==='evolution' ?
      {stage,original_task,trigger,task_model,route_heuristic:hint,...rest} : p;
    const started = Date.now();
    const res = await fetch('http://127.0.0.1:11434/api/chat',{
      method:'POST',headers:{'content-type':'application/json'},signal:AbortSignal.timeout(240000),
      body:JSON.stringify({model,stream:false,format:'json',keep_alive:'10m',
        messages:[{role:'system',content:system},{role:'user',content:JSON.stringify(payload)}],
        options:{seed:31,temperature:0,num_predict:maxOutput,num_ctx:contextLimit}})
    });
    if (!res.ok) throw new Error('Ollama HTTP '+res.status);
    const data = await res.json();
    const planner = new SemanticPlanner(configuration({semanticPlannerEnabled:true,semanticMaxRoutes:p.route_window_capacity}));
    Object.assign(planner.state,{routes:structuredClone(p.routes),active:p.active_route_id,
      nextRouteId:Number(p.next_route_id.slice(1)),pending:p.trigger,phase:'solving',
      archive:structuredClone(p.recent_evictions)});
    let outcome;
    try {
      planner.accept(JSON.parse(data.message.content),{...p.evidence,...p.control_events},1);
      const decision = planner.state.history.at(-1);
      outcome = {accepted:true,axis:decision.contrast?.dimension ?? null,selected:decision.to,
        evidence:decision.evidence_ids};
    } catch(error) {
      outcome = {accepted:false,error:error.message.slice(0,170)};
    }
    results.push({taskId,journal,seq,arm,...outcome,input:data.prompt_eval_count,output:data.eval_count,
      ms:Date.now()-started,finish:data.done_reason,requestSha256:hash([system,payload])});
    writeFileSync(output,JSON.stringify({model,contextLimit,maxOutput,eligible:eligible.length,results},null,2)+'\n');
    console.log(seq,arm,outcome.accepted,outcome.axis??outcome.error);
  }
}
