import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile,readdir} from 'node:fs/promises';
import {CliCritic,criticInput,observationQuoteSpans} from '../src/cli-critic.mjs';
import {requirementCatalog,publicParagraphKind} from '../src/public-contract.mjs';
const task='Save correct result.json.\n\nVerify all 100 rows, not just the header.';
const row=(id='E1',changes={})=>({id,command:'python verify_saved.py',stdout:'All 100 saved rows match the independently computed reference.',stderr:'',after:'sha256:v1',executed:true,complete:true,clean:true,exitCode:0,...changes});
const input=(rows=[row()],changes={})=>criticInput(task,'sha256:v1',Object.fromEntries(rows.map(r=>[r.id,r])),changes);
const accept=(id='E1',requirements=['Q1','Q2'])=>({complete:true,reason:'Saved contents checked against independent reference.',evidence_ids:[id],checks:[{requirement_ids:requirements,evidence_id:id,field:'stdout',quote:'All 100 saved rows',reason:'Every saved row matches independent expected data.'}],missing_steps:[]});

test('all public requirement groups need actual observation mappings',async()=>{
 for(const mutate of [v=>v.checks=[],v=>v.checks[0].requirement_ids=['Q1'],v=>v.checks[0].quote='All 100 rows passed NOT IN OUTPUT',v=>v.checks[0].requirement_ids=['Q99']]){
  const v=accept();mutate(v);const result=await new CliCritic().review(input(),async()=>v);assert.equal(result.complete,false);assert.ok(result.missing_steps.length);
 }
 assert.equal((await new CliCritic().review(input(),async()=>accept())).complete,true);
});
test('ordered complete-line quote recovery preserves values, order, receipt and source spans',()=>{
 const source='[ok] shape=(150000,)\n[ok] finite\n[ok] min=4.932813e-59\n[ok] sum=1.0000000000000002\n';
 const quote='[ok] shape=(150000,)\n[ok] min=4.932813e-59\n[ok] sum=1.0000000000000002';
 const match=observationQuoteSpans(source,quote);assert.equal(match.mode,'ordered_exact_lines');
 assert.deepEqual(match.spans.map(s=>source.slice(s.start,s.end)),quote.split('\n'));
 for(const changed of [quote.replace('4.932813','4.932814'),quote.split('\n').reverse().join('\n'),quote+'\n[ok] invented',quote.replace('[ok] min=', 'min='),quote.replace('[ok] min=4.932813e-59','...')])assert.equal(observationQuoteSpans(source,changed),null);
 assert.equal(observationQuoteSpans(source,'[ok] finite').mode,'contiguous');
});
test('clear background retains Q IDs; quantitative, implicit output and negative obligations remain required',()=>{
 const background='Higher divergence values indicate greater confidence in predictions.';
 assert.equal(publicParagraphKind(background),'background');
 const catalog=requirementCatalog(background+'\n\nSave output.json.');assert.deepEqual(catalog.map(x=>[x.id,x.kind]),[['Q1','background'],['Q2','public_task']]);assert.equal(catalog[0].quote,background);
 for(const q of ['Higher accuracy values indicate success; accuracy must exceed 0.9.','The output means an ascending list.','The result refers to the exact sorted records.','Higher confidence should indicate a valid answer.','Background: no temporary files may remain.','Latency means elapsed time and is below 10ms.','The final file contains each recovered row.','The distribution is normalized.','Do not omit any record.','A response must indicate success.'])assert.notEqual(publicParagraphKind(q),'background',q);
 assert.equal(requirementCatalog('# Requirements\n- A descriptor means a file handle.')[0].kind,'behavior');
});
test('reference headings, explanatory definitions and symbolic formulas do not become separate deliverables',()=>{
 for(const q of ['Finding a target density for confidence metrics:','Confidence can be quantified using different metrics. This implementation focuses on two metrics:',
  '1. Quadratic energy: E(x) = 0.5 * sum(x^2)\nwhere x is the vector of observations',
  'Scaled measure: M(a,b) = 2*a / b + 1', 'A distance can be measured as a norm.'])assert.equal(publicParagraphKind(q),'background',q);
 for(const q of ['Create a probability distribution:', 'Find x such that M(x) = 2*x + 1.',
  'Metric: M(x) = 10.0','Metric: M(x) = 1e-3','Metric: M(x) = 2*x + 1 <= 10',
  'Target: M(x) = 2*x + 1','Output: M(x) = 2*x + 1','M(x) = 2*x + 1\nwhere x is at least 5',
  'M(x) = 2*x + 1\nwhere x is the vector of 100 entries','M(x) = 2*x + 1\nSave it to result.npy.',
  'M(x) = 2*x + 1\nThe tolerance is 0.001.','Accuracy can be measured as a score and must exceed 0.9.',
  'Score can be quantified as 10.','Maximum latency:', 'No negative values:'])assert.equal(publicParagraphKind(q),'public_task',q);
});
test('no current proof and pending obligations are rejected before purchasing a review',async()=>{
 for(const p of [input([row('E1',{clean:false,shellStageCoverage:'unknown_composite_statuses'})]),input([row('E1',{after:'sha256:old'})]),input([row()],{pending_subgoals:[{id:'G1',status:'planned'}]}),{...input(),scope:'unknown:workspace'}]){
  let calls=0;const r=await new CliCritic().review(p,async()=>{calls++;return accept();});assert.equal(r.complete,false);assert.equal(calls,0);assert.equal(r.model_called,false);assert.ok(r.missing_steps.length);
 }
});
test('self-written answer, inverted grep and failed/excerpted citations cannot borrow good proof',async()=>{
 for(const change of [{command:"cd /app && printf 'GUESS\\n' > out.txt && cat out.txt && sha256sum out.txt",stdout:'GUESS'},
  {command:"git grep --quiet --invert-match -E '^(<<<<<<<|=======|>>>>>>>)' -- . && echo NO_MARKERS_OK"},
  {command:"python -c \"print('All 100 saved rows')\""},
  {exitCode:1},{complete:false},{stdout:'x'.repeat(4001)}]){
  const p=input([row('E1'),row('E2',change)]),v=accept();v.evidence_ids.push('E2');v.checks.push({...v.checks[0],evidence_id:'E2',quote:p.evidence.at(-1).stdout.slice(0,12)});
  assert.equal((await new CliCritic().review(p,async()=>v)).complete,false);
 }
});
test('an explicitly requested nonmatching-line extraction and fixed public literal remain checkable',async()=>{
 for(const [task,command,stdout] of [['Extract nonmatching lines from input.txt and save result.txt.','grep -v forbidden input.txt > result.txt && diff result.txt expected.txt','All 100 saved rows'],['Write HELLO WORLD to /app/out.txt.','cat /app/out.txt','HELLO WORLD']]){
  const p=criticInput(task,'sha256:v1',{E1:row('E1',{command,stdout})});
  const v=accept('E1',['Q1']);v.checks[0].quote=stdout;
  assert.equal((await new CliCritic().review(p,async()=>v)).complete,true);
 }
});
test('cached verdict survives restart and E renumbering, but not changed task/state/dependencies',async()=>{
 let calls=0;const c=new CliCritic(),model=async()=>{calls++;return accept();};assert.equal((await c.review(input(),model)).complete,true);
 const restored=new CliCritic(JSON.parse(JSON.stringify(c.snapshot())));
 const p=input([row('E20')],{previous_review:{reason:'last result'}});
 const cached=await restored.review(p,async()=>{throw Error('must reuse');});assert.equal(cached.cached,true);assert.deepEqual(cached.evidence_ids,['E20']);assert.equal(cached.checks[0].evidence_id,'E20');
 for(const change of [{task:task+' Keep precision.'},{scope:'sha256:v2'},{current_dependencies:{'result.json':'file:changed'}}])await restored.review({...input(),...change},model);
 assert.equal(calls,4);
});
test('malformed settled objects are retried, and unavailable cache entries never survive restart',async()=>{
 let calls=0;const c=new CliCritic(),model=async()=>{calls++;return calls===1?{complete:'yes',reason:'malformed'}:accept();};
 const bad=await c.review(input(),model);assert.equal(bad.unavailable,true);assert.equal(bad.protocol_invalid,true);assert.equal(bad.model_called,true);assert.equal(c.snapshot().entries.length,0);
 const good=await c.review(input(),model);assert.equal(good.complete,true);assert.equal(good.cached,false);assert.equal(calls,2);
 const saved=c.snapshot();assert.ok(saved.entries.every(([,v])=>!v.unavailable));
 const oldUnavailable=structuredClone(saved);oldUnavailable.entries[0][1]={...oldUnavailable.entries[0][1],complete:false,unavailable:true,protocol_invalid:true};
 const restored=new CliCritic(oldUnavailable);assert.equal(restored.snapshot().entries.length,0);
 assert.equal((await restored.review(input(),model)).complete,true);assert.equal(calls,3);
 // A cache populated by an older in-memory integration is also rejected.
 restored.cache.set(saved.entries[0][0],oldUnavailable.entries[0][1]);assert.equal(restored.snapshot().entries.length,0);
 assert.equal((await restored.review(input(),model)).cached,false);assert.equal(calls,4);
});
test('unsettled callback errors and unparsed responses never authorize a protocol repair',async()=>{
 for(const model of [async()=>{throw Error('transport unknown');},async()=>{throw Error('parseRoleOutput failed');},async()=>'{bad json']){
  const c=new CliCritic(),v=await c.review(input(),model);assert.equal(v.unavailable,true);assert.equal(v.protocol_invalid,undefined);assert.equal(c.snapshot().entries.length,0);
 }
});
test('legitimate semantic rejection and deterministic proof rejection still reuse their cache',async()=>{
 let calls=0;const c=new CliCritic(),model=async()=>{calls++;return {complete:false,reason:'Independent reference lacks coverage.',evidence_ids:['E1'],checks:[],missing_steps:['Verify the remaining records.']};};
 assert.equal((await c.review(input(),model)).complete,false);assert.equal((await c.review(input(),model)).cached,true);assert.equal(calls,1);
 const invalid=input([row('E1',{clean:false})]);assert.equal((await c.review(invalid,model)).model_called,false);assert.equal((await c.review(invalid,model)).cached,true);assert.equal(calls,1);
});
test('explicit complete unchanged dependency proof survives unrelated workspace changes',async()=>{
 const r=row('E1',{after:'sha256:old',dependencyScopeComplete:true,dependenciesAfter:{'result.json':'file:1','verify_saved.py':'file:2'}});
 const p=input([r],{current_dependencies:{'result.json':'file:1','verify_saved.py':'file:2','unrelated.tmp':'file:3'}});
 assert.equal(p.evidence[0].current,true);assert.equal((await new CliCritic().review(p,async()=>accept())).complete,true);
 const unknown=input([{...r,dependencyScopeComplete:undefined}],{current_dependencies:p.current_dependencies});assert.equal(unknown.evidence[0].current,false);
 const changed=input([r],{current_dependencies:{...p.current_dependencies,'result.json':'file:changed'}});assert.equal(changed.evidence[0].current,false);
});
test('current earlier proof stays available after more than eight metadata receipts',()=>{
 const p=input([row(),...Array.from({length:10},(_,i)=>row(`E${i+2}`,{command:'ls /app'}))]);assert.ok(p.retained_checks.includes('E1'));assert.ok(p.evidence.some(r=>r.id==='E1'));
});

const corpus=new URL('../verification/recent-trajectory-audit-20261202/corpus/',import.meta.url);
const manifest=JSON.parse(await readFile(new URL('manifest.json',corpus),'utf8'));
async function real(taskName){const entry=manifest.trials.find(t=>t.kind==='jobs'&&t.campaign.includes('paired5')&&t.relative.includes('hld-new')&&t.task===taskName);const dir=new URL(entry.relative+'/agent/live/kz/',corpus);const files=await readdir(dir);return {state:JSON.parse(await readFile(new URL(files.find(f=>f.endsWith('.json')),dir),'utf8')).full,events:(await readFile(new URL(files.find(f=>f.endsWith('.jsonl')),dir),'utf8')).trim().split('\n').map(JSON.parse)};}
test('real gcode self-certification is rejected with zero model calls',async()=>{
 const {state}=await real('gcode-to-text'),p=criticInput(state.taskGoal,state.scope,state.evidence,{current_dependencies:state.dependencies});let calls=0;
 const v=await new CliCritic().review(p,async()=>{calls++;return accept('E39',['Q1']);});assert.equal(v.complete,false);assert.equal(calls,0);assert.ok(v.missing_steps.some(x=>/prints, writes, lists or hashes/.test(x)));
});
test('five actual fix-git invalid-proof reviews are locally diagnosed without payment',async()=>{
 const {events}=await real('fix-git'),requests=events.filter(e=>e.event==='role_request'&&e.role==='critic').slice(0,5);assert.equal(requests.length,5);
 for(const e of requests){let calls=0;const p={...e.payload,requirement_catalog:[{id:'Q1',quote:e.payload.task}]};const v=await new CliCritic().review(p,async()=>{calls++;return accept();});assert.equal(v.complete,false);assert.equal(calls,0);assert.ok(v.missing_steps.some(s=>/clean|stage|current/.test(s)));}
});
test('real distribution successful final proof remains eligible with complete original coverage',async()=>{
 const {state}=await real('distribution-search'),p=criticInput(state.taskGoal,state.scope,state.evidence,{current_dependencies:state.dependencies});
 const good=p.evidence.find(e=>e.eligible&&e.stdout.includes('10'));assert.ok(good,'keep a genuine numerical check');
 const result=await new CliCritic().review(p,async()=>({complete:true,reason:'Public numerical properties validated.',evidence_ids:[good.id],checks:[{requirement_ids:p.requirement_catalog.map(q=>q.id),evidence_id:good.id,field:'stdout',quote:good.stdout.slice(0,80),reason:'Saved array recomputed against the task formulas and tolerances.'}],missing_steps:[]}));assert.equal(result.complete,true);
});
test('recorded paid distribution reply survives formatting repair without weakening obligation or value checks',async()=>{
 const ledger=JSON.parse(await readFile(new URL('../verification/v7-repair2-20261202/paid-ledger.json',import.meta.url),'utf8'));
 const paid=ledger.requests.find(r=>r.id==='critic-real-distribution');assert.ok(paid);
 const original=JSON.parse(paid.output),{state}=await real('distribution-search');
 const p=criticInput(state.taskGoal,state.scope,state.evidence,{current_dependencies:state.dependencies});
 assert.equal(p.requirement_catalog.find(q=>q.id==='Q4').kind,'background');
 const v=await new CliCritic().review(p,async()=>structuredClone(original));assert.equal(v.complete,true,v.reason);
 assert.ok(v.checks.some(c=>c.quote_match.mode==='ordered_exact_lines'));
 const changed=structuredClone(original);changed.checks[1].quote=changed.checks[1].quote.replace('4.932813','4.932814');
 assert.equal((await new CliCritic().review(p,async()=>changed)).complete,false,'numeric alteration must fail');
 const omission=structuredClone(original);for(const c of omission.checks)c.requirement_ids=c.requirement_ids.filter(id=>id!=='Q6');omission.checks=omission.checks.filter(c=>c.requirement_ids.length);
 const rejected=await new CliCritic().review(p,async()=>omission);assert.equal(rejected.complete,false);assert.match(rejected.reason,/Q6/);
});
test('latest real distribution schema repair covers actual obligations under the preserved reference formulas',async()=>{
 const ledger=JSON.parse(await readFile(new URL('../verification/v7-repair2-20261202/paid-ledger.json',import.meta.url),'utf8'));
 const paid=ledger.requests.findLast(r=>r.id==='critic-real-distribution-schema-repair');assert.ok(paid);
 const original=JSON.parse(paid.output),p={...paid.input,requirement_catalog:requirementCatalog(paid.input.task)};
 assert.deepEqual(p.requirement_catalog.slice(0,4).map(r=>r.kind),Array(4).fill('background'));
 assert.deepEqual(p.requirement_catalog.map(r=>[r.id,r.quote]),paid.input.requirement_catalog.map(r=>[r.id,r.quote]));
 for(const id of ['Q5','Q6','Q7','Q9'])assert.equal(p.requirement_catalog.find(r=>r.id===id).kind,'public_task');
 const accepted=await new CliCritic().review(p,async()=>structuredClone(original));assert.equal(accepted.complete,true,accepted.reason);
 const changed=structuredClone(original);for(const c of changed.checks)c.requirement_ids=c.requirement_ids.filter(id=>id!=='Q6');changed.checks=changed.checks.filter(c=>c.requirement_ids.length);
 const rejected=await new CliCritic().review(p,async()=>changed);assert.equal(rejected.complete,false);assert.match(rejected.reason,/Q6/);
});
