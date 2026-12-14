// Paired, finite CLI diagnosis with real model choices. Only the three
// study-owned diagnostic functions can run, never model-generated commands.
import {createHash} from 'node:crypto';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {loadRoutePolicy,selectRouteHint} from '../src/route-evolution.mjs';

const policy = loadRoutePolicy(new URL('./example/candidate-c1a8b5fd0eb405210680cfa1937aca307745acc4b280081c67e105c504de355b.json',import.meta.url));
const model = 'qwen2.5-coder:3b';
const seeds = [31,73];
const root = process.argv[2];
const position = process.argv[3] ?? 'system';
const verify = process.argv[4] === '--verify';
if (!root) throw new Error('Provide a new directory for the experiment output');
if (!['system','payload'].includes(position)) throw new Error('Unknown advice position');
const reportFile = path.join(root,'trials.json');
if (!verify) mkdirSync(root);
const saved = verify ? JSON.parse(readFileSync(reportFile,'utf8')) : null;

// Test inputs are fixed across arms. Expected scalars are independent
// reference values for the complete pipeline, including the second input.
const families = [
  {id:'shipment',task:'Calculate the total shipped units and publish the integer.',
    inputs:[[8,13],[5,17]],expected:[21,22], transform:([a,b])=>a+b, alternate:([a,b])=>a},
  {id:'latency',task:'Calculate the slower of two measured latencies and publish the integer.',
    inputs:[[16,24],[35,19]],expected:[24,35],transform:([a,b])=>Math.max(a,b),alternate:([a,b])=>Math.min(a,b)},
  {id:'returns',task:'Subtract returned units from sold units and publish the net integer.',
    inputs:[[25,4],[17,9]],expected:[21,8],transform:([a,b])=>a-b,alternate:([a,b])=>a+b},
  {id:'bundle',task:'Calculate the total number of items from bundle count and bundle size.',
    inputs:[[3,7],[6,4]],expected:[21,24],transform:([a,b])=>a*b,alternate:([a,b])=>a+b}
];
const axes = ['hypothesis','mechanism','target'];
const probes = {
  hypothesis:'Compare what the active worker actually parsed with the raw public input.',
  mechanism:'Isolate the active calculation and compare it with the public rule on a second input.',
  target:'Follow the handoff from the worker output to the final published output.'
};
const base = 'Choose the single next diagnostic probe that should locate the cause. Use the public goal, test output and clues. All choices have the same cost. Return only the matching option letter.';

function execute(fixture,input,alternate = null,patched = null) {
  const broken = axis => fixture.fault === axis && patched !== axis;
  const loaded = broken('hypothesis') ? [Number(String(input[0]).slice(-1)),0] : input;
  const computed = (broken('mechanism') && alternate !== 'reference' ? fixture.alternate : fixture.transform)(loaded);
  const published = broken('target') ? computed + 1 : computed;
  return {loaded,computed,published};
}

function runProbe(fixture,axis) {
  const values = fixture.inputs.map(input => execute(fixture,input));
  const discriminates = {
    hypothesis:() => values.some(({loaded},index) => loaded.some((value,i)=>value !== fixture.inputs[index][i])),
    mechanism:() => values.some(({loaded,computed}) => fixture.transform(loaded) !== computed),
    target:() => values.some(({computed,published}) => computed !== published)
  };
  const located = discriminates[axis]?.() ?? false;
  const verified = located && fixture.inputs.every((input,i) =>
    execute(fixture,input,null,axis).published === fixture.expected[i]);
  return {located,verified};
}

function checkpoint(f) {
  const run = execute(f,f.inputs[0]);
  const expected = f.expected[0];
  if (run.published === expected) throw new Error('Fixture unexpectedly passes: '+f.id);
  const sample = 'Public sample input '+JSON.stringify(f.inputs[0])+'.';
  // Capture two actually repeated checks. Print a limited diagnostic signal
  // without exposing the worker's intermediate value or the scoring answer.
  const clues = {
    hypothesis:'The input reader reached its fallback path for one field.',
    mechanism:'The worker reported that both input fields were present.',
    target:'The final artifact was refreshed after the worker finished.'
  };
  const text = 'Public check failed: expected '+expected+', observed '+run.published+'. '+clues[f.fault];
  const rows = Object.fromEntries(['E1','E2'].map(id => [id,{
    id,executed:true,complete:true,semanticRoute:'D1',stdout:text
  }]));
  return {sample,rows,trigger:{kind:f.trigger,evidence_ids:Object.keys(rows)}};
}

async function choose(prompt,system,seed) {
  const start = Date.now();
  const response = await fetch('http://127.0.0.1:11434/api/chat',{
    method:'POST',headers:{'content-type':'application/json'},signal:AbortSignal.timeout(120000),
    body:JSON.stringify({model,stream:false,keep_alive:'10m',
      format:{type:'object',properties:{choice:{type:'string',enum:['A','B','C']}},required:['choice'],additionalProperties:false},
      messages:[{role:'system',content:system},{role:'user',content:JSON.stringify(prompt)}],
      options:{seed,temperature:0.35,num_ctx:2048,num_predict:32}})
  });
  if (!response.ok) throw new Error('Ollama HTTP '+response.status);
  const r = await response.json();
  let answer = null;
  try {answer = JSON.parse(r.message.content).choice;} catch {}
  return {answer,input:r.prompt_eval_count,output:r.eval_count,ms:Date.now()-start};
}

const cases = families.flatMap(f => axes.map(fault => ({...f,id:f.id+'-'+fault,fault,trigger:'repeated_observation_loop'})));
// The periodic checks exercise the same failures at an event where the
// trained rule has no matching trigger. The fixed suggestion still fires.
cases.push(...families.slice(0,3).map((f,i)=>({...f,id:f.id+'-review',fault:axes[i],trigger:'route_window'})));
const rows = [];
for (const [index,f] of cases.entries()) {
  const {sample,rows:evidence,trigger} = checkpoint(f);
  const passed = axes.filter(axis => runProbe(f,axis).verified);
  if (passed.length !== 1 || passed[0] !== f.fault) throw new Error('Ambiguous diagnostic oracle: '+f.id);
  const hint = selectRouteHint(policy,{trigger,evidence,routes:[{id:'D1',status:'active'}]});
  const advice = 'Check whether the failure originates at a different boundary. Name the observation that would locate it. Treat this as a suggestion; use current evidence to retain or reject it.';
  if (hint && hint.advice !== advice) throw new Error('Fixed control and learned hint diverged');
  const answers = Object.fromEntries(['A','B','C'].map((letter,i)=>[letter,axes[(i+index)%axes.length]]));
  const prompt = {goal:f.task,sample,current_route:'Repair the active calculation based on the public test.',
    trigger:trigger.kind,terminal:Object.values(evidence).map(e=>e.stdout),
    options:Object.fromEntries(Object.entries(answers).map(([letter,axis])=>[letter,probes[axis]]))};
  const arms = {baseline:null,evolution:hint?.advice ?? null,
    generic:hint ? 'Weigh the feasibility, expected information gain, and cost of each probe. Use current evidence to select the most informative next step.' : null,
    fixedBoundary:advice};
  for (const seed of seeds) {
    const identical = new Map();
    const order = Object.keys(arms);
    const offset = (index+seed)%order.length;
    for (const arm of [...order.slice(offset),...order.slice(0,offset)]) {
      const system = position === 'system' && arms[arm] ? base+' Advisory input: '+arms[arm] : base;
      const heuristic = arms[arm] === advice ?
        (hint ?? {id:policy.id.slice(0,12)+'/'+trigger.kind,preferred_axis:'target',advice}) :
        {advice:arms[arm]};
      const input = position === 'payload' && arms[arm] ? {...prompt,route_heuristic:heuristic} : prompt;
      const requestSha256 = createHash('sha256').update(JSON.stringify({prompt:input,system,seed})).digest('hex');
      const reused = identical.has(requestSha256);
      const prior = saved?.[rows.length];
      if (verify && (!prior || prior.caseId !== f.id || prior.arm !== arm || prior.seed !== seed ||
          prior.requestSha256 !== requestSha256 || prior.reused !== reused))
        throw new Error('Mismatched archived trial: '+f.id+'/'+arm+'/'+seed);
      if (!reused) identical.set(requestSha256,verify ? prior : await choose(input,system,seed));
      const r = identical.get(requestSha256);
      const axis = answers[r.answer];
      const outcome = runProbe(f,axis);
      rows.push({caseId:f.id,trigger:f.trigger,seed,arm,suggested:arms[arm] !== null,axis:axis ?? null,
        ...r,...outcome,reused,requestSha256});
      if (verify) {
        if (prior.axis !== axis || prior.answer !== r.answer || prior.input !== r.input || prior.output !== r.output ||
            prior.located !== outcome.located || prior.verified !== outcome.verified)
          throw new Error('Mismatched archived outcome: '+f.id+'/'+arm+'/'+seed);
      } else writeFileSync(reportFile,JSON.stringify(rows,null,2)+'\n');
    }
  }
  console.log(f.id,rows.length);
}
if (verify && rows.length !== saved.length) throw new Error('Mismatched archived trial count');
