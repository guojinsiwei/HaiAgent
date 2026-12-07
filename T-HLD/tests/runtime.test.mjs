import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { LlmAdapter } from '@deepseek-ai/dsh-llm';
import { runTask, UsageLedger, BudgetStop, RecoveringCompaction, extractiveCheckpoint } from '../src/dsh.mjs';

// These adapters never make network calls. They exercise the actual DSH loop.
class Fixture extends LlmAdapter {
  constructor(respond) { super(); this.respond = respond; this.requests = []; this.messageSnapshots = []; }
  async *stream(options) {
    this.requests.push(options);
    this.messageSnapshots.push(JSON.stringify(options.messages));
    const reply = await this.respond(options, this.requests.length);
    if (reply.fail) throw new Error(reply.fail);
    const block = reply.tool ? { type:'tool-call', id:`call-${this.requests.length}`, name:reply.tool, arguments:JSON.stringify(reply.args??{}) }
      : {type:'text',text:reply.text??'done'};
    if (reply.preamble) {
      yield {type:'block-start',index:0,blockType:'text'};
      yield {type:'block-end',index:0,block:{type:'text',text:reply.preamble}};
    }
    const index=reply.preamble?1:0;
    yield {type:'block-start',index,blockType:block.type};
    yield {type:'block-end',index,block};
    if (!reply.noUsage) yield {type:'usage',usage:reply.usage??{inputTokens:20,outputTokens:10,cacheReadTokens:4}};
    yield {type:'finish',reason:{kind:reply.finish??(reply.tool?'tool-calls':'stop')}};
  }
}
const model={provider:'fixture',model:'fixture-model'};
async function temporary(t) {
  const path=await mkdtemp(join(tmpdir(),'t-hld-native-'));
  t.after(()=>rm(path,{recursive:true,force:true})); return path;
}
const plain=()=>({status:{state:'submitted'},panel:()=> 'initial-panel',beforeStep:async()=> 'initial-panel',beforeFinish:async()=>null,
  observe:async()=> 'FILTERED',readEvidence:async()=> 'original evidence',admit:()=>null});
const registerProbe=(ctx,execute=async()=>({stdout:'ok',exitCode:0}))=>ctx.tools.register({name:'probe',description:'Offline test probe',
  parameters:{type:'object',properties:{command:{type:'string'}}},
  output:{schema:{type:'object'},render:(_,v)=>[{type:'text',text:v.stdout}]},execute});

test('append-only native snapshots retain immutable prefix and filtered tool evidence',async t=>{
  let panel='initial-panel';
  const adapter=new Fixture((_,n)=>n<3?{tool:'probe'}:{text:'submitted answer'});
  const directory=await temporary(t);
  const result=await runTask({task:'inspect',directory,model,adapter,tools:false,
    controllerFactory:()=>({...plain(),panel:()=>panel,beforeStep:async()=>panel,observe:async()=>{panel='updated-panel';return 'FILTERED';}}),
    setup:ctx=>registerProbe(ctx,async()=>({stdout:'NOISY_RAW'.repeat(5000),exitCode:0}))});
  assert.equal(result.status,'submitted',JSON.stringify(result)); assert.equal(result.officialSuccess,null);
  assert.equal(result.answer,'submitted answer'); assert.equal(adapter.requests.length,3);
  for (let i=0;i<adapter.requests.length;i++) assert.equal(JSON.stringify(adapter.requests[i].messages),adapter.messageSnapshots[i]);
  assert.deepEqual(adapter.requests[1].messages.slice(0,adapter.requests[0].messages.length),adapter.requests[0].messages);
  const last=JSON.stringify(adapter.requests.at(-1).messages.map(m=>m.content));
  assert.ok(last.includes('FILTERED'));assert.ok(!last.includes('NOISY_RAW'));
  assert.ok(last.includes('initial-panel')); assert.equal(last.match(/updated-panel/g)?.length,1);
  assert.equal(result.usage.accountedTokens,102);
  await assert.rejects(runTask({task:'duplicate',directory,model,adapter,tools:false}),/EEXIST/);
});

test('all auxiliary, solver and evidence reads share limits; aux max is not inflated',async t=>{
  let planned=false, fetched=false;
  const adapter=new Fixture((o,n)=>o.system==='aux'?{text:'planned'}:n===2?{tool:'thld_evidence',args:{id:'fixture'}}:{text:'done'});
  const result=await runTask({task:'inspect',directory:await temporary(t),model,adapter,tools:false,
    controllerFactory:({complete})=>({...plain(),beforeStep:async()=>{if(!planned){planned=true;await complete({role:'planner',system:'aux',prompt:'plan',maxTokens:1024});}return 'plan';},
      readEvidence:async()=>{fetched=true;return 'raw-page';}})});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.ok(fetched);
  assert.deepEqual(result.usage.records.map(r=>r.role),['planner','solver','solver']);
  assert.equal(result.usage.tools,1);assert.equal(adapter.requests[0].maxTokens,1024);
});

test('explicit host user-stop still ends execution before the next model call',async t=>{
  let admissions=0, executions=0;
  const adapter=new Fixture(()=>({tool:'probe',args:{command:'time same'}}));
  const result=await runTask({task:'bounded refusal',directory:await temporary(t),model,adapter,tools:false,
    controllerFactory:()=>({...plain(),admit:()=>{admissions++;if(admissions===2)return 'Host is checking cancellation';if(admissions>2)throw new BudgetStop('user_stop','User requested stop');return null;}}),
    setup:ctx=>registerProbe(ctx,async()=>{executions++;return {stdout:'ok',exitCode:0};})});
  assert.equal(result.status,'stopped',JSON.stringify(result));assert.equal(result.stopReason,'user_stop');
  assert.equal(adapter.requests.length,3);assert.equal(executions,1);
});

test('host budget remains enforced and caches count once; there is no heuristic token ceiling',()=>{
  for(const limits of [{maxTokens:0},{maxRequests:0},{maxTools:601},{auxiliaryMaxOutputTokens:16385},{profile:'unknown'}])
    assert.throws(()=>new UsageLedger(limits));
  const ledger=new UsageLedger({maxTokens:10000});
  const row=ledger.reserve({messages:[],maxTokens:10},'solver');
  ledger.settle(row,{inputTokens:100,outputTokens:5,cacheReadTokens:20,cacheWriteTokens:3},'stop');
  assert.equal(ledger.total,128);ledger.limits.maxTokens=128;assert.throws(()=>ledger.reserve({messages:[],maxTokens:10},'critic'),e=>e.code==='THLD_STOP');
});

test('defaults give solver the complete HLD allowance and accept explicit matched config',()=>{
  const ledger=new UsageLedger({profile:'hld-matched',maxTokens:null,maxTools:600,maxOutputTokens:16384,auxiliaryMaxOutputTokens:16384});
  assert.equal(ledger.limits.maxTokens,null);
  const r=ledger.reserve({messages:[],maxTokens:16384},'solver');assert.ok(r.reservedTokens>16384);
  assert.equal(new UsageLedger().limits.maxRequests,400);
  assert.equal(new UsageLedger().limits.maxTokens,null);
  assert.equal(new UsageLedger().limits.maxCostMicroCny,8000000);
  assert.equal(new UsageLedger({maxTokens:20000000}).limits.maxTokens,20000000);
});

test('tool limit is stopped outcome, preserving artifacts and official score unknown',async t=>{
  const adapter=new Fixture(()=>({tool:'probe'}));
  const directory=await temporary(t);
  const result=await runTask({task:'budget',directory,model,adapter,tools:false,limits:{maxTools:1},controllerFactory:plain,setup:registerProbe});
  assert.equal(adapter.requests.length,2);assert.equal(result.status,'stopped',JSON.stringify(result));
  assert.equal(result.officialSuccess,null);assert.equal(result.stopReason,'tool_budget_exhausted');
  assert.equal(JSON.parse(await readFile(join(directory,'result.json'),'utf8')).usage.requests,2);
});

test('explicit unlimited analysis can exceed 400 while all usage remains accounted',()=>{
  const ledger=new UsageLedger({maxRequests:null});
  for(let i=0;i<501;i++){
    const row=ledger.reserve({messages:[],maxTokens:10},'solver');
    ledger.settle(row,{inputTokens:100,outputTokens:10,cacheReadTokens:20},'stop');
  }
  assert.equal(ledger.summary().requests,501);assert.equal(ledger.total,501*130);
});

test('400-call cap shares one admission counter across solver, roles and compaction',()=>{
  const ledger=new UsageLedger();
  for(let i=0;i<400;i++){
    const r=ledger.reserve({messages:[],maxTokens:10},['solver','planner','monitor','critic','compaction'][i%5]);
    ledger.settle(r,{inputTokens:1,outputTokens:1},'stop');
  }
  assert.throws(()=>ledger.reserve({messages:[],maxTokens:10},'solver'),e=>e.reason==='request_budget_exhausted');
  assert.equal(ledger.summary().requests,400);assert.equal(ledger.summary().unknown,0);
});

test('native request ceiling stops before dispatch without creating an unknown 401st reservation',async t=>{
  const adapter=new Fixture(()=>({tool:'probe'}));const directory=await temporary(t);
  const result=await runTask({task:'Host-authorized request ceiling.',directory,model,adapter,tools:false,limits:{maxRequests:2},controllerFactory:plain,setup:registerProbe});
  assert.equal(result.status,'stopped');assert.equal(result.stopReason,'request_budget_exhausted');
  assert.equal(adapter.requests.length,2);assert.equal(result.usage.requests,2);assert.equal(result.usage.unknown,0);
  assert.equal(JSON.parse(await readFile(join(directory,'effective-config.json'),'utf8')).limits.maxRequests,2);
});

test('cost reservation cannot be reduced below the actual serialized input allowance',async t=>{
  const adapter=new Fixture(()=>({text:'done'}));
  const result=await runTask({task:'long input '.repeat(1000),directory:await temporary(t),model,adapter,tools:false,
    limits:{maxOutputTokens:10,maxCostMicroCny:1000,inputCeilingTokens:1},controllerFactory:plain});
  assert.equal(result.status,'stopped',JSON.stringify(result));assert.equal(result.stopReason,'cost_exhausted');
  assert.equal(adapter.requests.length,0);assert.equal(result.usage.requests,0);
  const ledger=new UsageLedger({maxCostMicroCny:10000,inputCeilingTokens:1});
  const row=ledger.reserve({messages:[{role:'user',content:[{type:'text',text:'input'}]}],maxTokens:10},'solver');
  assert.ok(row.reservedMicroCny>1000,'cost reservation includes serialized input and fixed envelope allowance');
});

test('direct native runner obeys remaining campaign tokens and CNY cost before dispatch',async t=>{
  for(const [budget,reason] of [
    [{maxTokens:10,maxCost:1},'budget_exhausted'],
    [{maxTokens:100000,maxCost:0.000001,currency:'CNY'},'cost_exhausted']
  ]) {
    const adapter=new Fixture(()=>({text:'done'}));
    const directory=await temporary(t);
    const result=await runTask({task:'campaign cap',directory,model,adapter,tools:false,budget,controllerFactory:plain});
    assert.equal(result.status,'stopped',JSON.stringify(result));assert.equal(result.stopReason,reason);
    assert.equal(adapter.requests.length,0);assert.equal(result.usage.requests,0);
    const effective=JSON.parse(await readFile(join(directory,'effective-config.json'),'utf8'));
    assert.equal(effective.limits.maxTokens,budget.maxTokens);
    assert.equal(effective.limits.maxCostMicroCny,Math.floor(budget.maxCost*1000000));
    assert.equal(effective.limits.inputCeilingTokens,128000);
  }
  for(const budget of [null,{maxTokens:null,maxCost:1},{maxTokens:100,maxCost:Infinity},
    {maxTokens:100,maxCost:1e-9},{maxTokens:100,maxCost:1,currency:'USD'}]) {
    const adapter=new Fixture(()=>({text:'done'}));
    await assert.rejects(runTask({task:'invalid budget',directory:await temporary(t),model,adapter,tools:false,budget,controllerFactory:plain}),/budget/);
    assert.equal(adapter.requests.length,0);
  }
});

test('unknown transport usage remains reserved with no replay',async t=>{
  const adapter=new Fixture(()=>({fail:'transport lost'}));
  const result=await runTask({task:'unknown',directory:await temporary(t),model,adapter,tools:false,controllerFactory:plain});
  assert.equal(result.status,'engineering_failure');assert.equal(adapter.requests.length,1);
  assert.equal(result.usage.unknown,1);assert.ok(result.usage.accountedTokens>0);
});

test('shared tool ceiling includes evidence retrieval',async t=>{
  let reads=0;
  const adapter=new Fixture(()=>({tool:'thld_evidence',args:{id:'fixture'}}));
  const result=await runTask({task:'read bounded pages',directory:await temporary(t),model,adapter,tools:false,
    limits:{maxTools:1},controllerFactory:()=>({...plain(),readEvidence:async()=>{reads++;return 'page';}})});
  assert.equal(reads,1);assert.equal(result.status,'stopped');assert.equal(adapter.requests.length,2);
});

test('native compaction is charged and retains valid tool history under smaller working window',async t=>{
  let solverCalls=0;
  const adapter=new Fixture(o=>o.purpose==='compaction'?{text:'Probe succeeded. Continue with the remaining public check.'}
    :++solverCalls<=12?{tool:'probe',preamble:`discussion ${solverCalls} `.repeat(700)}:{text:'done'});
  const result=await runTask({task:'bounded native context',directory:await temporary(t),model,adapter,tools:false,
    controllerFactory:plain,setup:registerProbe});
  assert.equal(result.status,'submitted',JSON.stringify(result));
  assert.ok(result.usage.records.some(r=>r.role==='compaction'));
  assert.ok(JSON.stringify(adapter.requests.at(-1).messages).length<100000);
});

test('actual Controller, filter and native loop submit only cited successful execution',async t=>{
  let solverCalls=0;
  const adapter=new Fixture(options=>{
    if(options.system){
      const p=JSON.parse(options.messages[0].content[0].text);
      if(p.contract.startsWith('Return {route:'))return {text:JSON.stringify({route:'Inspect requirements and verify with the public check.',checks:['Public check passes.']})};
      const id=p.context.match(/Evidence ([a-f0-9]+)/)?.[1];
      return {text:JSON.stringify({complete:true,reason:'Public check passed.',evidence:[id]})};
    }
    return ++solverCalls===1?{tool:'probe',args:{command:'pytest public_check.py'}}:{text:'Ready for external grading.'};
  });
  const result=await runTask({task:'Make public check pass.',directory:await temporary(t),model,adapter,tools:false,
    setup:ctx=>registerProbe(ctx,async()=>({stdout:'1 passed',exitCode:0}))});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.equal(result.controller.state,'submitted');
  assert.equal(result.officialSuccess,null);assert.equal(result.controller.protocolErrors,0);
  assert.deepEqual(result.usage.records.map(r=>r.role),['planner','solver','solver','critic']);
});

test('repeated probes can continue through alternative routes to a verified solution',async t=>{
  let plans=0,execs=0;
  const adapter=new Fixture(options=>{
    if(!options.system)return execs<12?{tool:'probe',args:{command:'time kernel'}}:{text:'Solution verified.'};
    const p=JSON.parse(options.messages[0].content[0].text);
    const id=p.context.match(/Evidence ([a-f0-9]+)/)?.[1];
    if(p.contract.startsWith('Return {complete:'))return {text:JSON.stringify({complete:true,reason:'The final custom check passed.',evidence:[id]})};
    if(p.contract.startsWith('Return {replan:'))return {text:JSON.stringify({replan:true,reason:'No task improvement.',progress:[]})};
    plans++;
    const routes=['Measure initial kernel.','Replace dense multiplication with sparse factorization.','Use a proven optimized numerical library.'];
    return {text:JSON.stringify({route:routes[Math.min(plans-1,2)],checks:['Public tests pass.'],
      ...(plans===1?{}:{change:{dimension:'mechanism',before:routes[plans-2],after:routes[plans-1],reason:'Repeated timing has no improvement.',evidence:[id]}})})};
  });
  const result=await runTask({task:'Optimize and verify the kernel.',directory:await temporary(t),model,adapter,tools:false,
    setup:ctx=>registerProbe(ctx,async()=>({stdout:`elapsed ${++execs}.1 ms`,exitCode:0}))});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.equal(result.officialSuccess,null);
  assert.equal(execs,12);assert.ok(adapter.requests.length>12);
});

test('invalid roles and unrecognized checks preserve late solution in the actual native loop',async t=>{
  let execs=0;
  const adapter=new Fixture(options=>options.system?{text:'{malformed role reply'}:
    execs<20?{tool:'probe',args:{command:execs===19?'pytest -q':'python custom_solver.py --refine 1'}}:{text:'All original criteria are verified.'});
  const result=await runTask({task:'Refine a solution and run the custom evaluator.',directory:await temporary(t),model,adapter,tools:false,
    setup:ctx=>registerProbe(ctx,async()=>({stdout:++execs===20?'1 passed':`custom accuracy after iteration ${execs}: still improving`,exitCode:0}))});
  assert.equal(execs,20);assert.equal(result.status,'submitted',JSON.stringify(result));
  assert.ok(result.controller.protocolErrors>=2);assert.equal(result.controller.review,'unavailable');
  assert.equal(result.officialSuccess,null);
});

test('native platform shell executes through the complete controller and filter without a model service',async t=>{
  let solverCalls=0;
  const adapter=new Fixture(options=>{
    if(options.system){
      const p=JSON.parse(options.messages[0].content[0].text);
      if(p.contract.startsWith('Return {route:'))return {text:JSON.stringify({route:'Print and inspect the requested smoke marker.',checks:['The shell prints T-HLD-NATIVE-SMOKE.']})};
      const id=p.context.match(/Evidence ([a-f0-9]+)/)?.[1];
      assert.match(p.context,/T-HLD-NATIVE-SMOKE/);
      return {text:JSON.stringify({complete:true,reason:'Native shell printed the requested marker.',evidence:[id]})};
    }
    return ++solverCalls===1?{tool:process.platform==='win32'?'pwsh':'bash',args:{
      command:process.platform==='win32'?"Write-Output 'T-HLD-NATIVE-SMOKE'":"printf '%s\\n' 'T-HLD-NATIVE-SMOKE'",
      description:'Print the offline native smoke marker'}}:{text:'Native shell smoke marker verified.'};
  });
  const directory=await temporary(t);
  const result=await runTask({task:'Print T-HLD-NATIVE-SMOKE using the native shell.',directory,cwd:directory,model,adapter});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.equal(result.officialSuccess,null);
  assert.equal(result.usage.tools,1);assert.equal(result.controller.protocolErrors,0);
});

test('upstream file tools read, write and edit actual files without losing source text',async t=>{
  const directory=await temporary(t);const file=join(directory,'solution.py');
  const steps=[{tool:'write',args:{file_path:file,content:'x = 1\n'}},{tool:'read',args:{file_path:file}},
    {tool:'edit',args:{file_path:file,old_string:'x = 1',new_string:'x = 2'}},{tool:'read',args:{file_path:file}},{text:'verified'}];
  const adapter=new Fixture((_,n)=>steps[n-1]);
  const result=await runTask({task:'Write, inspect and edit a solution file.',directory,cwd:directory,model,adapter,controllerFactory:plain});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.equal(await readFile(file,'utf8'),'x = 2\n');
  assert.match(JSON.stringify(adapter.requests.at(-1).messages),/x = 2/);
});

test('durable image tool carries the image on an explicitly image-capable route',async t=>{
  const directory=await temporary(t),file=join(directory,'sample.png');
  const {default:sharp}=await import('sharp');
  await writeFile(file,await sharp({create:{width:8,height:8,channels:3,background:{r:255,g:0,b:0}}}).png().toBuffer());
  const adapter=new Fixture((_,n)=>n===1?{tool:'read_image',args:{file_path:file}}:{text:'image delivered'});
  const resolve=adapter.resolveModel.bind(adapter);adapter.resolveModel=async(...args)=>({...await resolve(...args),inputModalities:['text','image']});
  const result=await runTask({task:'Read the provided image.',directory,cwd:directory,model,adapter,controllerFactory:plain});
  assert.equal(result.status,'submitted',JSON.stringify(result));
  const rendered=JSON.stringify(adapter.requests.at(-1).messages);assert.ok(rendered.includes('image'),rendered.slice(-300));
  assert.ok(!rendered.includes('does not declare image input'));assert.ok(!rendered.includes('Error:'),rendered.slice(-1000));
});

test('repeat intervention reaches the solver as a native steering message without denying execution',async t=>{
  let tools=0;
  const adapter=new Fixture(options=>{
    if(options.system){const p=JSON.parse(options.messages[0].content[0].text);
      if(p.contract.startsWith('Return {complete:'))return {text:JSON.stringify({complete:true,reason:'Verified.',evidence:p.shownEvidenceIds.slice(0,1)})};
      if(p.contract.startsWith('Return {replan:'))return {text:JSON.stringify({replan:false,reason:'Continue.',progress:[]})};
      return {text:JSON.stringify({route:'Implement then verify.',checks:['Requirements pass.']})};}
    return tools<7?{tool:'probe',args:{command:'benchmark same'}}:{text:'verified'};
  });
  const result=await runTask({task:'Continue repeated checks with actionable guidance.',directory:await temporary(t),model,adapter,tools:false,
    setup:ctx=>registerProbe(ctx,async()=>({stdout:`elapsed: ${++tools} ms`,exitCode:0}))});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.equal(tools,7);
  assert.ok(adapter.messageSnapshots.some(s=>s.includes('Execution review:')));
});

test('verified public runtime facts reach model context and effective configuration',async t=>{
  const directory=await temporary(t),fact='Portable Python: /opt/kz-python/bin/python3; packages are not guaranteed.';
  const adapter=new Fixture(()=>({text:'acknowledged'}));
  const result=await runTask({task:'Inspect interpreter availability.',directory,model,adapter,tools:false,controllerFactory:plain,runtimeFacts:[fact]});
  assert.equal(result.status,'submitted');assert.ok(adapter.messageSnapshots[0].includes(fact));
  assert.deepEqual(JSON.parse(await readFile(join(directory,'effective-config.json'),'utf8')).runtimeFacts,[fact]);
});

test('failed compaction cooldown preserves solver opportunities and confirmed overflow bypasses it',async()=>{
  const engine=Object.create(RecoveringCompaction.prototype);engine.recovery=new WeakMap();
  const agent={};let attempts=0;
  engine.compactAttempt=async()=>{attempts++;throw new Error('summarization truncated at the token cap (incomplete checkpoint)');};
  await assert.rejects(engine.compactIfNeeded(agent,'pressure',new AbortController().signal),/truncated/);
  for(let i=0;i<7;i++)assert.equal(await engine.compactIfNeeded(agent,'pressure',new AbortController().signal),null);
  assert.equal(attempts,1);
  await assert.rejects(engine.compactIfNeeded(agent,'context-overflow',new AbortController().signal),/truncated/);
  assert.equal(attempts,2);
  engine.compactAttempt=async()=>({shadowedSeqs:[1,2]});
  assert.ok(await engine.compactIfNeeded(agent,'context-overflow',new AbortController().signal));
  assert.equal(engine.recovery.get(agent).failures,0);
});

test('extractive fallback preserves quoted task/state, deduplicates evidence and invents no usage',()=>{
  const user={role:'user',content:[{type:'text',text:'Implement all original requirements.'}]};
  const tool={role:'tool',content:[{type:'text',text:'@abc exit=1\nActual check failed.'}]};
  const state={role:'user',content:[{type:'text',text:'T-HLD state\nMissing artifact: output.txt'}]};
  const decision={role:'assistant',content:[{type:'text',text:'Artifact is /app/output.dat; accuracy is still unverified.'}]};
  const r=extractiveCheckpoint({messages:[user,...Array(100).fill(tool),decision,state]});
  assert.match(r.summary[0].text,/Implement all original requirements/);assert.match(r.summary[0].text,/Missing artifact/);
  assert.equal(r.summary[0].text.match(/Actual check failed/g).length,1);
  assert.equal(r.usage,undefined);assert.equal(r.llmStreamCall,undefined);
  assert.match(r.summary[0].text,/\/app\/output.dat/);assert.match(r.summary[0].text,/claims remain unverified/);
});

test('actual native transaction commits an extractive checkpoint after settled summary truncation',async t=>{
  let solverCalls=0;
  const adapter=new Fixture(o=>o.purpose==='compaction'?{text:'incomplete checkpoint',finish:'max-tokens'}:
    ++solverCalls<=12?{tool:'probe',preamble:`discussion ${solverCalls} `.repeat(700)}:{text:'done'});
  const directory=await temporary(t);
  const result=await runTask({task:'Preserve original requirements during compaction.',directory,model,adapter,tools:false,controllerFactory:plain,setup:registerProbe});
  assert.equal(result.status,'submitted',JSON.stringify(result));
  assert.ok(result.usage.records.some(r=>r.role==='compaction'&&r.finish==='max-tokens'&&r.status==='settled'));
  assert.ok(adapter.messageSnapshots.some(s=>s.includes('Local extractive checkpoint')));
  assert.ok(result.usage.requests<30,'failed checkpoint does not consume the task in a per-step retry storm');
});

test('stalled native execution commits a local recovery without ending the task or buying a model summary',async t=>{
  let execs=0;
  const adapter=new Fixture(options=>{
    if(options.system){const p=JSON.parse(options.messages[0].content[0].text);
      if(p.contract.startsWith('Return {complete:'))return {text:JSON.stringify({complete:true,reason:'Final check passed.',evidence:p.shownEvidenceIds.slice(0,1)})};
      if(p.contract.startsWith('Return {replan:'))return {text:JSON.stringify({replan:true,reason:'Implement the route.',progress:[]})};
      return {text:JSON.stringify({route:'Implement and validate the requested artifact.',checks:['Original requirements pass.']})};}
    return execs<10?{tool:'probe',args:{command:'repeat unchanged benchmark'}}:{text:'verified'};
  });
  const directory=await temporary(t);
  const result=await runTask({task:'Deliver the artifact without losing original requirements.',directory,model,adapter,tools:false,
    setup:ctx=>registerProbe(ctx,async()=>({stdout:`elapsed: ${++execs} ms`,exitCode:0}))});
  assert.equal(result.status,'submitted',JSON.stringify(result));assert.equal(execs,10);
  const recovery=(await readFile(join(directory,'recovery.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);
  assert.ok(recovery.some(x=>x.committed&&x.modelCalls===0),JSON.stringify(recovery));
  assert.ok(adapter.messageSnapshots.some(s=>s.includes('Execution recovery checkpoint')));
});
