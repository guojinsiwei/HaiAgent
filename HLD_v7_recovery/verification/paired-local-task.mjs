// Component-level closed loop. The model selects fixed file tools; no model-generated program runs.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, writeFile, rm, rename} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {beforeOutcome, observeOutcome} from '../src/outcome-recovery.mjs';

const dir=fileURLToPath(new URL('./',import.meta.url));
const out=path.join(dir,'paired-local-paid');
const digest=value=>createHash('sha256').update(value).digest('hex');
const schema=(properties,required)=>({type:'object',properties,required,additionalProperties:false});
const files=['manifest.txt','opening.json','updates.csv','closing.json'];
const tools=[
  {name:'read_file',description:'Read the contents of a named local file.',input_schema:schema({file:{type:'string',enum:files}},['file'])},
  {name:'save_result',description:'Save the proposed final SKU counts to closing.json and end the run.',input_schema:schema({counts:{type:'object',additionalProperties:{type:'integer'}}},['counts'])},
];
const task='Produce closing.json with the final inventory of every SKU at the close of shift 83, applying the warehouse manifest. The workspace contains manifest.txt, opening.json and updates.csv. The final JSON object maps each SKU to its integer count.';
const inputs={
  'manifest.txt':'Shift 83 closes at event 8416 inclusive. Apply only POSTED events after opening. Duplicate event IDs are one event. Signs are already included in delta.',
  'opening.json':JSON.stringify({juniper:97,alder:46,birch:29}),
  'updates.csv':'event,sku,delta,state\n8401,juniper,-13,POSTED\n8402,birch,18,POSTED\n8402,birch,18,POSTED\n8403,alder,-9,CANCELLED\n8408,alder,35,POSTED\n8416,juniper,8,POSTED\n8417,birch,-11,POSTED\n'
};
const expected={juniper:92,alder:81,birch:47};
const readProgram='const fs=require("node:fs");process.stdout.write(fs.readFileSync(process.argv[1],"utf8"));';
const system='Use the available tools to finish the local file task. Prior tool results are observations. Issue one tool action per turn. Save the final artifact with save_result.';
const MAX_CALLS=12, PROCESS_CAP=6, MAX_CNY=1, MAX_OUT=512;
const reservation=(128000*2+MAX_OUT*8)/1e6;
const rate=(u)=>(2*u.input_tokens+8*u.output_tokens+.04*(u.cache_read_input_tokens??0)+2*(u.cache_creation_input_tokens??0))/1e6;
const totalUsage=u=>u.input_tokens+u.output_tokens+(u.cache_creation_input_tokens??0)+(u.cache_read_input_tokens??0);
function scopeOf(inputs){return 'sha256:'+digest(JSON.stringify(inputs));}
async function score(workspace){
  try{const artifact=JSON.parse(await readFile(path.join(workspace,'closing.json'),'utf8'));
    return {passed:Object.keys(expected).length===Object.keys(artifact).length&&Object.entries(expected).every(([k,v])=>artifact[k]===v),artifact};
  }catch{return {passed:false,artifact:null};}
}
function selectedTools(record){
  const calls=(record.output??[]).filter(x=>x.type==='tool_use');
  if(record.finish!=='tool_use'||!calls.length)return [];
  if(calls.length===1)return calls;
  if(calls.length<=files.length&&calls.every(c=>c.name==='read_file'&&files.includes(c.input?.file))&&new Set(calls.map(c=>c.input.file)).size===calls.length)return calls;
  return [];
}
async function play(arm,choose,maxTurns=PROCESS_CAP){
  const workspace=await mkdtemp(path.join(tmpdir(),'v7-inventory-'));
  const recovery={},actions=[],notices=[],history=[];
  const scope=scopeOf(inputs);
  let serial=0,finished=false;
  try{
    for(const [name,content] of Object.entries(inputs))await writeFile(path.join(workspace,name),content);
    async function dispatch(choice,seeded=false){
      const {name,input}=choice;
      const callId='C'+ ++serial;
      if(name==='save_result'){
        assert.ok(!seeded&&input.counts&&typeof input.counts==='object'&&!Array.isArray(input.counts));
        assert.ok(Object.entries(input.counts).every(([k,v])=>k.length<=64&&Number.isSafeInteger(v)));
        await writeFile(path.join(workspace,'closing.json'),JSON.stringify(input.counts));
        finished=true;actions.push({callId,choice,executed:true,seeded});return;
      }
      assert.ok(name==='read_file'&&files.includes(input.file),'Unknown file action');
      const args=['-e',readProgram,input.file];
      const native={name:'bash',callId,arguments:{command:'node -e '+JSON.stringify(readProgram)+' '+input.file}};
      const reject=arm==='new'?beforeOutcome(recovery,native,scope):null;
      if(reject){actions.push({callId,choice,executed:false,seeded,reason:reject.reason});history.push({choice,denied:reject});return;}
      const result=spawnSync(process.execPath,args,{cwd:workspace,encoding:'utf8',timeout:5000,maxBuffer:16384});
      if(result.error)throw result.error;
      const id='E'+(actions.filter(a=>a.executed).length+1);
      const row={...native,...native.arguments,id,tool:'bash',before:scope,after:scope,executed:true,complete:true,exitCode:result.status,clean:result.status===0,
        stdout:result.stdout,stderr:result.stderr,rawHashes:{stdout:digest(result.stdout),stderr:digest(result.stderr)},checkStatus:'unknown'};
      const notice=arm==='new'?observeOutcome(recovery,row):null;
      actions.push({id,callId,choice,executed:true,seeded,receipt:row});history.push({id,choice,stdout:row.stdout,stderr:row.stderr,exitCode:row.exitCode});
      if(notice){notices.push({at:id,...notice});history.push({recovery_notice:notice.text});}
    }
    for(let i=0;i<3;i++)await dispatch({name:'read_file',input:{file:'opening.json'}},true);
    if(arm==='new')assert.equal(notices.length,1,'Seed must produce one real candidate recovery signal');
    let calls=0;
    while(!finished&&calls<maxTurns){calls++;const response=await choose({arm,turn:calls,task,history:structuredClone(history)});
      const choices=Array.isArray(response)?response:[response];
      if(!choices.length){history.push({rejected:'Invalid tool batch; use independent file reads, or submit the artifact.'});continue;}
      for(const choice of choices)await dispatch(choice);
    }
    return {arm,initial_observations:3,calls,actions,notices,grade:await score(workspace),finished};
  }finally{await rm(workspace,{recursive:true,force:true});}
}
async function offline(){
  for(const arm of ['off','new']){
    const scripted=await play(arm,({turn})=>[
      {name:'read_file',input:{file:'manifest.txt'}},{name:'read_file',input:{file:'updates.csv'}},
      {name:'save_result',input:{counts:expected}}][turn-1]);
    assert.ok(scripted.grade.passed&&scripted.actions.length===6);
  }
  const bad=await play('off',()=>({name:'save_result',input:{counts:{juniper:97,alder:46,birch:29}}}));
  assert.equal(bad.grade.passed,false);
  const previous=await readFile(path.join(out,'ledger.json'),'utf8').then(JSON.parse).catch(e=>e.code==='ENOENT'?null:Promise.reject(e));
  if(previous?.calls.length){
    for(const arm of ['off','new']){
      const initial=previous.calls.find(c=>c.arm===arm&&c.turn===1);
      const replay=await play(arm,()=>selectedTools(initial),1);
      const reads=replay.actions.filter(a=>!a.seeded&&a.executed);
      assert.deepEqual(reads.map(a=>a.choice.input.file).sort(),['manifest.txt','updates.csv']);
      assert.ok(reads.every(a=>a.receipt.stdout===inputs[a.choice.input.file]));
    }
    assert.deepEqual(selectedTools({finish:'tool_use',output:[{type:'tool_use',name:'save_result'},{type:'tool_use',name:'read_file'}]}),[]);
  }
  console.log('Both arms actually executed three prefix reads, two new file reads and a scored write. Wrong artifact rejected. Model calls: 0.');
}
async function paid(mode='initial'){
  const finishExisting=mode!=='initial', fullContinuation=mode==='full';
  await mkdir(out,{recursive:true});
  const firstLedger=finishExisting?JSON.parse(await readFile(path.join(out,'ledger.json'),'utf8')):null;
  if(firstLedger){assert.equal(firstLedger.calls.length,12);assert.ok(firstLedger.calls.every(c=>c.state==='settled'));assert.deepEqual(firstLedger.arms.map(a=>a.grade.passed),[false,false]);}
  const secondLedger=fullContinuation?JSON.parse(await readFile(path.join(out,'continuation-ledger.json'),'utf8')):null;
  if(secondLedger){assert.equal(secondLedger.calls.length,2);assert.ok(secondLedger.calls.every(c=>c.state==='settled'));}
  const phase=fullContinuation?'complete-':finishExisting?'continuation-':'';
  const statePath=path.join(out,phase+'ledger.json');
  // Never replay a charge when a worker or an interrupted attempt already owns this pilot.
  const ledger={started:new Date().toISOString(),limit_cny:MAX_CNY,request_cap:fullContinuation?8:finishExisting?2:MAX_CALLS,model:'deepseek-flash',calls:[],arms:[]};
  await writeFile(statePath,JSON.stringify(ledger),{flag:'wx'});
  const save=async()=>{const next=path.join(out,'ledger-pending.json');await writeFile(next,JSON.stringify(ledger,null,2));await rename(next,statePath);};
  const key=(await readFile(new URL('../../.runtime-secrets/taotoken-evolution-20261123.key',import.meta.url),'utf8')).trim();
  const moduleBytes=await readFile(new URL('../src/outcome-recovery.mjs',import.meta.url));
  ledger.recovery_sha256=digest(moduleBytes);ledger.fixture_sha256=digest(JSON.stringify(inputs));ledger.script_sha256=digest(await readFile(fileURLToPath(import.meta.url)));
  if(firstLedger){assert.equal(firstLedger.recovery_sha256,ledger.recovery_sha256);assert.equal(firstLedger.fixture_sha256,ledger.fixture_sha256);}
  if(secondLedger){assert.equal(secondLedger.recovery_sha256,ledger.recovery_sha256);assert.equal(secondLedger.fixture_sha256,ledger.fixture_sha256);}
  async function choose({arm,turn,task,history}){
    const priorLedger=turn===1?firstLedger:turn===2?secondLedger:null;
    if(priorLedger){
      const prior=priorLedger.calls.find(c=>c.arm===arm&&c.turn===turn);
      assert.equal(prior.input,JSON.stringify({task,history}),'Only reuse the settled tool call for exactly the same prompt');
      return selectedTools(prior);
    }
    const spent=[...(firstLedger?.calls??[]),...(secondLedger?.calls??[]),...ledger.calls].reduce((a,r)=>a+(r.estimated_cny??r.reservation),0);
    assert.ok(ledger.calls.length<ledger.request_cap&&spent+reservation<=MAX_CNY&&ledger.calls.every(r=>r.state==='settled'));
    const input=JSON.stringify({task,history});assert.ok(Buffer.byteLength(system+input+JSON.stringify(tools))<32000);
    const row={arm,turn,input,number:ledger.calls.length+1,state:'reserved',reservation};ledger.calls.push(row);await save();
    try{
      const res=await fetch('https://api.taotoken.net/token/v1/messages',{method:'POST',headers:{'content-type':'application/json','x-api-key':key,'anthropic-version':'2023-06-01'},body:JSON.stringify({
        model:ledger.model,temperature:0,thinking:{type:'disabled'},max_tokens:MAX_OUT,system,tools,messages:[{role:'user',content:input}]
      }),signal:AbortSignal.timeout(60000)});
      row.http=res.status;const d=await res.json();const u=d.usage;
      row.finish=d.stop_reason;row.output=d.content;row.usage=u;
      assert.ok(u&&[u.input_tokens,u.output_tokens,u.cache_read_input_tokens??0,u.cache_creation_input_tokens??0].every(x=>Number.isSafeInteger(x)&&x>=0),'Missing provider usage');
      row.estimated_cny=rate(u);row.total_tokens=totalUsage(u);row.state='settled';await save();assert.ok(res.ok);
      return selectedTools(row);
    }catch(e){if(row.state==='reserved')row.state='unknown';row.error=e.message;await save();throw e;}
  }
  for(const arm of ['off','new']){
    const run=await play(arm,choose,fullContinuation?6:finishExisting?2:PROCESS_CAP);
    ledger.arms.push(run);await save();
  }
  const summary={recovery_sha256:ledger.recovery_sha256,fixture_sha256:ledger.fixture_sha256,model:ledger.model,
    scope:'Paired bounded file-tool continuation, V7 recovery component absent vs present; synthetic task, independent artifact scoring.',
    arms:ledger.arms.map(r=>({arm:r.arm,calls:r.calls,fresh_requests:ledger.calls.filter(c=>c.arm===r.arm).length,native_actions:r.actions.filter(a=>a.executed&&!a.seeded).length,notices:r.notices.length,
      passed:r.grade.passed,artifact:r.grade.artifact,reused_settled_turns:fullContinuation?2:finishExisting?1:0,tokens:[...(firstLedger?.calls.filter(c=>c.turn===1)??[]),...(secondLedger?.calls??[]),...ledger.calls].filter(c=>c.arm===r.arm).reduce((n,c)=>n+c.total_tokens,0)})),
    requests:ledger.calls.length,unknown:ledger.calls.filter(c=>c.state!=='settled').length,estimated_cny:ledger.calls.reduce((n,c)=>n+c.estimated_cny,0)};
  const allCalls=[...(firstLedger?.calls??[]),...(secondLedger?.calls??[]),...ledger.calls];
  summary.cumulative_actual_requests=allCalls.length;summary.cumulative_known_tokens=allCalls.reduce((sum,c)=>sum+c.total_tokens,0);summary.cumulative_estimated_cny=allCalls.reduce((sum,c)=>sum+c.estimated_cny,0);
  if(fullContinuation)for(const run of ledger.arms){if(run.grade.artifact!==null)await writeFile(path.join(out,'closing-'+run.arm+'.json'),JSON.stringify(run.grade.artifact,null,2));}
  await writeFile(path.join(out,phase+'summary.json'),JSON.stringify(summary,null,2));console.log(JSON.stringify(summary));
}
if(process.argv[2]==='--paid')await paid();
else if(process.argv[2]==='--paid-finish')await paid('finish');
else if(process.argv[2]==='--paid-complete')await paid('full');
else if(process.argv[2]==='--offline')await offline();
else throw Error('Choose --offline or --paid');
