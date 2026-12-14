// Coverage uses only pre-decision planner requests. The optional local probe
// generates new model answers, validates them in Delta's planner, and runs no tools.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {loadTraining,propose,routeEpisodes} from '../evolution/propose.mjs';
import {seedWorkflow} from '../src/workflow.mjs';
import {runRouteWorkflow,workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {configuration} from '../src/policy.mjs';

const local = process.argv.slice(2);
if (local.length && !(local.length === 1 && local[0] === '--local-model')) throw Error('Optional argument: --local-model');
const here = fileURLToPath(new URL('./',import.meta.url));
const train = loadTraining(path.join(here,'historical-train.json'));
const parent = seedWorkflow();
const child = propose(parent,train);
const held = JSON.parse(readFileSync(path.join(here,'historical-replay.json'),'utf8'));
const matches = [];
const coverage = [];
for (const run of held.runs) {
  assert.ok(!child.excludedTaskIds.includes(run.taskId));
  const dir = path.resolve(here,run.trial,'agent/live/kz');
  const journals = readdirSync(dir).filter(n=>n.endsWith('.jsonl'));
  assert.equal(journals.length,1);
  const bytes = readFileSync(path.join(dir,journals[0]));
  assert.equal(createHash('sha256').update(bytes).digest('hex'),run.journalSha256);
  let decisions = 0, affected = 0;
  for (const line of bytes.toString('utf8').trim().split(/\r?\n/)) {
    const e = JSON.parse(line);
    if (e.event !== 'role_request' || e.role !== 'semantic_planner') continue;
    decisions++;
    if (!Object.hasOwn(child.workflow.branches,e.payload.trigger?.kind)) continue;
    affected++;
    if (!e.system.includes('existing_evaluations')) continue;
    const context = {...e.payload,memories:[],advice:null};
    matches.push({taskId:run.taskId,seq:e.commitSeq,context,system:e.system});
  }
  coverage.push({taskId:run.taskId,plannerRequests:decisions,matchingRequests:affected,journalSha256:run.journalSha256});
}
const report = {
  sourceHash:workflowSourceIdentity().sourceHash,
  seed:parent.id,candidate:child.id,mutation:child.mutation,
  train:train.runs.map(r=>({taskId:r.taskId,executedRouteChanges:routeEpisodes(r.events).length})),
  coverage
};

if (local.length) {
  // Fixed selection criterion independent of grades, replies, and experimental arm.
  const point = matches.sort((a,b)=>JSON.stringify(a.context).length - JSON.stringify(b.context).length || a.seq-b.seq)[0];
  assert.ok(point,'Expected a matching public planner request');
  process.env.HLD_PLANNER_PROTOCOL = '3';
  const model = 'qwen2.5-coder:3b';
  const arms = [];
  for (const snapshot of [parent,child]) {
    const c = structuredClone(point.context);
    const planner = new SemanticPlanner(configuration({semanticPlannerEnabled:true,semanticMaxRoutes:c.route_window_capacity}));
    Object.assign(planner.state,{routes:c.routes,active:c.active_route_id,phase:'solving',pending:c.trigger,
      nextRouteId:Number(c.next_route_id.slice(1)),taskModel:c.task_model});
    const calls = [], events = [];
    let error = null;
    try {
      await runRouteWorkflow({snapshot,trigger:c.trigger.kind,context:c,plannerPrompt:point.system,
        remainingRequests:()=>8-calls.length,signal:AbortSignal.timeout(450000),
        record:(event,data)=>events.push({event,...data}),
        async request(role,system,payload) {
          const res = await fetch('http://127.0.0.1:11434/api/chat',{method:'POST',
            headers:{'content-type':'application/json'},signal:AbortSignal.timeout(120000),
            body:JSON.stringify({model,stream:false,format:'json',keep_alive:'3m',
              messages:[{role:'system',content:system},{role:'user',content:JSON.stringify(payload)}],
              options:{temperature:0,seed:31,num_ctx:16384,num_predict:1000}})});
          if (!res.ok) throw Error('Local model HTTP '+res.status);
          const reply = await res.json();
          calls.push({role,input:reply.prompt_eval_count,output:reply.eval_count,finish:reply.done_reason});
          if (!reply.done || reply.done_reason !== 'stop') throw Error('Local model response incomplete');
          return JSON.parse(reply.message.content);
        },
        accept(answer,guard,protocol) {
          planner.accept(answer,{...c.evidence,...c.control_events},1,guard,protocol);
          return {routeId:planner.state.active,revision:planner.state.revision};
        }});
    } catch (err) {error = err.message;}
    arms.push({workflowId:snapshot.id,calls,events,error,acceptedRoute:error ? null : planner.state.active});
  }
  report.localProbe = {model,taskId:point.taskId,commitSeq:point.seq,arms};
}
console.log(JSON.stringify(report,null,2));
