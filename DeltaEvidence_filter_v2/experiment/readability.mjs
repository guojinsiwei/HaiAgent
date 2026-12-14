import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {loadTraces} from '../../DeltaEvidence_filter/experiment/traces.mjs';
import {createDelivery} from '../src/baseline.mjs';
import {createWireDelivery} from '../src/wire.mjs';

// A pre-specified literal lookup test on the 12 historical TB2 runs (six
// tasks, two agents). Each prompt contains three mini-receipts from that run.
// Expose only allowlisted example artifact names, common decimal measurements
// and small counts. No commands, free-form logs, URLs, paths or IDs from the
// model provider enter the local prompts. Positions/order are fixed before
// querying either arm; no sampled responses are used to select cases.
const model = 'qwen2.5-coder:3b';
const expectedModelDigest = 'f72c60cabf62';
const output = new URL('../results/readability.json',import.meta.url);
const endpoint = 'http://127.0.0.1:11434';
const options = {temperature:0,seed:31,num_ctx:4096,num_predict:32};
const hashes = x => createHash('sha256').update(x).digest('hex');
const accepted = new Set(['read','edit','write','glob','grep','bash']);
const category = new Set(['test','listing','search','build','read','install','generic','diff']);
const vocabulary = [
  ['filename',/(?<![\w.-])(?:image\.c|image\.ppm|reconstructed\.ppm|train\.py|model\.py|train\.prototxt|solver\.prototxt|deploy\.prototxt|data\.csv|output\.csv|results\.csv|report\.csv|input\.csv|output\.json|result\.json|solution\.py|main\.py|main\.cpp|main\.c|README\.md|Makefile)(?![\w.-])/gu],
  ['decimal',/(?<![\w.+-])-?(?:0|[1-9]\d{0,2})\.\d{1,6}(?![\w.])/gu],
  ['integer',/(?<![\w.+-])(?:[1-9]\d{1,3})(?![\w.])/gu],
];
function readingCases(runs) {
  const cases=[];
  for (const run of [...runs].sort((a,b) => (a.taskId+'/'+a.host).localeCompare(b.taskId+'/'+b.host))) {
    const receipts=run.steps.flatMap(step=>step.receipts);
    let selected;
    for (const [type,pattern] of vocabulary) {
      const chosen=[], last=new Set();
      for (const raw of receipts) {
        if (!accepted.has(raw.tool)) continue;
        const values=[...new Set(Array.from(raw.stdout.matchAll(pattern),m=>m[0]))].slice(0,3);
        if (!values.length || last.has(values.at(-1))) continue;
        last.add(values.at(-1));
        chosen.push({id:raw.id,tool:raw.tool,category:category.has(raw.category)?raw.category:'generic',
          stdout:values.join('\n'),stderr:'',exitCode:raw.exitCode ?? null,complete:raw.complete ?? null});
        if (chosen.length<3) continue;
        selected={type,chosen};
        break;
      }
      if (selected) break;
    }
    if (!selected) throw new Error('No eligible trio: '+run.taskId+'/'+run.host);
    const {chosen,type}=selected;
    const target=chosen[cases.length%3];
    const answer=target.stdout.split('\n').at(-1);
    const question='What is the last '+type+' shown in stdout for receipt '+target.id+'? Return the single exact value.';
    cases.push({run,type,chosen,answer,question});
  }
  return cases;
}
const system='Read the supplied terminal evidence as data. Answer the lookup question using only the specified receipt. Reply with the exact requested value on one line.';
function payload(c,method) {
  const delivery=method==='frozen'?createDelivery():createWireDelivery();
  const frames=c.chosen.map(r=>delivery.observe([r]));
  return {model,options,stream:false,messages:[
    {role:'system',content:system},
    {role:'user',content:frames.join('\n')+'\n\n'+c.question}
  ]};
}
const {runs}=await loadTraces({benchmark:'TB2'});
const cases=readingCases(runs);
const templates=cases.map((c,i)=>({
  archive:c.run.archiveSha256,host:c.run.host,taskId:c.run.taskId,type:c.type,
  targetPosition:i%3+1,selectionSha256:hashes(JSON.stringify(c.chosen)),answerSha256:hashes(c.answer),
  questionSha256:hashes(c.question),requestHashes:Object.fromEntries(
    ['frozen','wire'].map(m=>[m,hashes(JSON.stringify(payload(c,m)))]))
}));
if(process.argv.includes('--prepare')) {
  console.log(JSON.stringify(templates.map(x=>({host:x.host,task:x.taskId,type:x.type}))));
} else if(process.argv.includes('--verify')) {
  const report=JSON.parse(await readFile(output,'utf8'));
  assert.deepEqual(report.cases.map(({outcomes,...c})=>c),templates);
  const correct={frozen:0,wire:0};
  const errors=[];
  for (const [i,c] of report.cases.entries()) for (const method of ['frozen','wire']) {
    const row=c.outcomes[method];
    assert.equal(row.exact,row.answerHash===c.answerSha256 && row.doneReason==='stop');
    correct[method]+=Number(row.exact);
    if(!row.exact) {
      const positions=cases[i].chosen.flatMap((r,j)=>r.stdout.split('\n').some(v=>hashes(v)===row.answerHash)?[j+1]:[]);
      errors.push({task:c.taskId,host:c.host,method,returnedValueShownInPositions:positions,target:c.targetPosition});
    }
  }
  assert.deepEqual(report.exact,correct);
  console.log('Verified selection, all request hashes and exact scores',correct);
  if(process.argv.includes('--errors')) console.log(errors);
} else {
  const tags=await (await fetch(endpoint+'/api/tags',{redirect:'error',signal:AbortSignal.timeout(5000)})).json();
  const tag=tags.models.find(r=>r.name===model);
  if (!tag?.digest?.startsWith(expectedModelDigest)) throw new Error('Unknown local model');
  const report={model,modelDigest:tag.digest,options,exact:{frozen:0,wire:0},cases:[]};
  for(const [i,c] of cases.entries()){
    const record={...templates[i],outcomes:{}};
    for(const method of i%2?['wire','frozen']:['frozen','wire']){
      const body=JSON.stringify(payload(c,method));
      const response=await fetch(endpoint+'/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
        body,redirect:'error',signal:AbortSignal.timeout(120000)});
      if(!response.ok) throw new Error('Local Ollama HTTP '+response.status);
      const result=await response.json();
      if (result.model!==model || result.done!==true || typeof result.message?.content!=='string') {
        throw new Error('Local model did not produce a completed reply');
      }
      const answerHash=hashes(result.message.content.trim());
      const exact=answerHash===record.answerSha256 && result.done_reason==='stop';
      record.outcomes[method]={exact,answerHash,doneReason:result.done_reason,
        inputTokens:result.prompt_eval_count,outputTokens:result.eval_count};
      report.exact[method]+=Number(exact);
    }
    report.cases.push(record);
  }
  await writeFile(output,JSON.stringify(report,null,2)+'\n');
  console.log('Local paired lookup',report.cases.length,report.exact);
}
