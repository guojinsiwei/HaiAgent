import {test} from 'node:test';
import assert from 'node:assert/strict';
import {AsyncLocalStorage} from 'node:async_hooks';
import {existsSync,writeFileSync,readFileSync,mkdirSync,mkdtempSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {createHash} from 'node:crypto';
import {wrapPrefix,canonicalObservation} from './prefix.mjs';

const model='gpt-6.2-sol';
const json=path=>JSON.parse(readFileSync(path,'utf8'));
const sha=text=>createHash('sha256').update(text).digest('hex');
function response(calls) {
  const output=calls.length?calls:[{type:'message',role:'assistant',content:[{type:'output_text',text:'A route.'}]}];
  const events=output.map((item,output_index)=>({type:'response.output_item.done',item,output_index}));
  events.push({type:'response.completed',response:{model,status:'completed',output}});
  return new Response(events.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''));
}
function setup(t) {
  const base=mkdtempSync(join(tmpdir(),'prefix-test-')),tapePath=join(base,'parent','tape.json');
  t.after(()=>rmSync(base,{force:true,recursive:true}));
  return {base,tapePath,arm:(arm,changes={})=>{
    const directory=join(base,arm),dir=join(directory,'kz'),session=arm+'-session';
    mkdirSync(dir,{recursive:true});
    const taskGoal=changes.taskGoal??'Find a regression.',taskInstruction={sha256:sha(taskGoal)};
    const scope='sha256:'+sha('workspace'),context=new AsyncLocalStorage();
    const full={scope,taskGoal,taskInstruction,evidence:{},usage:{tools:0},observed:0,route:{model}};
    const config={experiment:'fixture',task:'swegym:example',arm,directory};
    let count=0,paid=0;
    const log=[],add=(event,detail)=>log.push({session,event,time:Date.now(),...detail});
    add('canonical_task_bound',{instruction:taskInstruction});
    const calls=['read','glob','grep'].map((name,i)=>({type:'function_call',call_id:'call_'+i,id:'fc_'+i,
      name:i===0&&changes.unsafe?'bash':name,arguments:JSON.stringify({path:'file'+i})}));
    if(changes.shell)Object.assign(calls[0],{name:'bash',arguments:JSON.stringify(changes.shell)});
    const saved=[];
    const request=wrapPrefix(config,async()=>{
      paid++;
      if(arm==='child')assert.equal(json(join(directory,'prefix-proof.json')).verified,true);
      if(changes.guardError)throw Error('provider_failure');
      return response(count===1?calls.slice(0,2):count===2?calls.slice(2):[]);
    },context,{tapePath});
    function observe(items) {
      for(const item of items){
        const callId=item.call_id+'|'+item.id;
        add('tool_admitted',{callId,name:item.name});
      }
      for(const item of items.toReversed()) {
        const callId=item.call_id+'|'+item.id, id='E'+(++full.observed);
        full.usage.tools++;
        const evidence=full.evidence[id]={callId,id,tool:item.name,before:scope,after:scope,key:sha(item.arguments),
          executed:true,complete:true,command:item.name+' '+item.arguments,stdout:changes.output??'test',
          stderr:'',nativeToolError:false};
        if(item.name==='bash')Object.assign(evidence,{command:changes.shell?.command??'unknown',
          stdout:changes.listing??'test',exitCode:0,...changes.receipt});
        if(item.name==='grep')Object.assign(evidence,{stdout:changes.grep??'test',...changes.grepReceipt});
        add('outcome',{callId:changes.binding?'detached':callId,evidence});
      }
    }
    function plan() {
      const active='D1',revision=1,trigger={kind:'initial'};
      full.semanticPlanner={phase:'solving',revision,active,routes:[{id:active,status:'active',goal:changes.goal??'Read'}],
        bindings:changes.pending?{unresolved:{}}:{},calls:1,history:[],pending:null};
      add('semantic_planner_started',{trigger});
      add('semantic_plan_accepted',{active,revision});
      add('semantic_route_selected',{revision,source:'planner',from:null,to:active});
      add('train_decision',{state:'solo',route:active,rivals:[],revision,action:arm==='parent'?'native':'deepen'});
    }
    async function invoke(role) {
      const number=++count;
      add('request_admitted',{role});
      writeFileSync(join(dir,'state.jsonl'),log.map(e=>JSON.stringify(e)).join('\n'));
      writeFileSync(join(dir,'state.json'),JSON.stringify({session,state:{pending:null},full}));
      const result=await context.run({role,number},()=>request('mock',{body:JSON.stringify({model})}));
      saved.push(await result.text());
      add('request_completed',{role,completed:true});
    }
    async function run() {
      await invoke('solver');observe(calls.slice(0,2));
      await invoke(changes.role??'solver');observe(calls.slice(2));
      await invoke('semantic_planner');plan();
      await invoke('solver');
    }
    return {run,invoke,directory,saved,get paid(){return paid;}};
  }};
}

test('replay two real tool rounds and planner, allow a different decision only after proof',async t=>{
  const f=setup(t),p=f.arm('parent'),c=f.arm('child');
  await p.run(); await p.invoke('critic');assert.equal(p.paid,5);
  const data=json(f.tapePath);assert.equal(data.logical_count,3);assert.equal(data.state.tools,3);
  await c.run();assert.equal(c.paid,1);
  assert.deepEqual(c.saved.slice(0,3),p.saved.slice(0,3));
  assert.equal(json(join(c.directory,'prefix-proof.json')).state_sha256,data.state_sha256);
  await c.invoke('critic');assert.equal(c.paid,2);
});
for(const change of [{output:'difference'},{pending:true},{binding:true},{goal:'other route'},
                    {taskGoal:'different task'},{role:'critic'}]) {
  test('block payment on '+Object.keys(change)[0],async t=>{
    const f=setup(t);await f.arm('parent').run();
    const c=f.arm('child',change);
    await assert.rejects(c.run(),/prefix_/);
    await assert.rejects(c.invoke('solver'),/prefix_blocked/);
    assert.equal(c.paid,0);assert.equal(existsSync(join(c.directory,'prefix-proof.json')),false);
    assert.equal(json(join(c.directory,'provider-stop.json')).kind,'prefix_replication');
  });
}
test('unsafe tool means parent-only and child fails closed',async t=>{
  const f=setup(t),p=f.arm('parent',{unsafe:true});
  await p.run();assert.equal(p.paid,4);assert.equal(existsSync(f.tapePath),false);
  assert.equal(json(join(p.directory,'prefix-skip.json')).reason,'prefix_unsafe_tool');
  const c=f.arm('child');await assert.rejects(c.run(),/prefix_/);assert.equal(c.paid,0);
});
test('corrupted tape never serves a replay',async t=>{
  const f=setup(t);await f.arm('parent').run();
  const data=json(f.tapePath); data.tape[0].body=data.tape[0].body.replaceAll('read','bash');
  writeFileSync(f.tapePath,JSON.stringify(data));
  const c=f.arm('child');await assert.rejects(c.run(),/prefix_identity/);
  assert.equal(c.saved.length,0);assert.equal(c.paid,0);
});
test('guard errors after proof are never retried here',async t=>{
  const f=setup(t);await f.arm('parent').run();
  const c=f.arm('child',{guardError:true});
  await assert.rejects(c.run(),/provider_failure/);assert.equal(c.paid,1);
});

const one='pandas/core/groupby/generic.py\nLine 864:     def fillna(\nLine 2386:     def fillna(';
const two='pandas/core/generic.py\nLine 6879:     def fillna(';
const grep='Found 3 matches\n\n'+one+'\n\n'+two;
const reordered='Found 3 matches\n\n'+two+'\n\n'+one;
test('grep reorders complete file groups only, keeping hierarchy, count, and whitespace',async t=>{
  const normalize=s=>canonicalObservation('grep',{},s);
  assert.equal(normalize(grep),reordered);
  assert.equal(normalize(reordered),reordered);
  assert.equal(normalize(grep+'\n'),reordered+'\n');
  for(const malformed of [grep.replace('3 matches','4 matches'),grep.replace(two,one),grep+'\npartial',
      grep.replace('Line 864:', 'Line 864'),grep.replace('Line 2386:', 'Line 2386: line truncated to 500 chars')])
    assert.equal(normalize(malformed),malformed);
  assert.equal(canonicalObservation('read',{},grep),grep);
  const f=setup(t),p=f.arm('parent',{grep}),c=f.arm('child',{grep:reordered});
  await p.run();await c.run();assert.equal(c.paid,1);
  for(const change of [reordered.replace('Line 6879:', 'Line 6880:'),
      reordered.replace('groupby','other'),reordered.replace('     def','    def'),
      reordered.replace('864:','TEMP:').replace('2386:','864:').replace('TEMP:','2386:')]){
    const f=setup(t),c=f.arm('child',{grep:change});
    await f.arm('parent',{grep}).run();
    await assert.rejects(c.run(),/prefix_state_mismatch/);
    assert.equal(c.paid,0);
  }
});

const shell={timeoutMs:10000,workdir:'/app',command:'ls -la /app /opt/experiment',description:'Inspect workspace'};
const listing='/app:\ntotal 16\ndrwx------ 3 1021 1022 4096 Dec 15 04:28 .\n'+
  'drwxr-xr-x 1 root root 4096 Dec 15 04:28 ..\n-rw------- 1 1021 1022  952 Dec 15 04:28 EVO_TASK.md\n'+
  'drwxr-xr-x 5 1021 1022 4096 Oct 18 15:40 api_docs\n\n/opt/experiment:\ntotal 12\n'+
  'drwxr-xr-x 2 root root 4096 Dec 15 04:28 .\ndrwxr-xr-x 1 root root 4096 Dec 15 04:28 ..\n'+
  '-rw-rw-r-- 1 1021 1022 1146 Oct 19 06:12 client.py\n';
test('the observed AppWorld listing keeps all substantive metadata and excludes sandbox creation times',async t=>{
  const later=listing.replaceAll('Dec 15 04:28','Jan  5 01:00');
  const normalized=canonicalObservation('bash',shell,listing);
  assert.equal(normalized,canonicalObservation('bash',shell.command,later));
  assert.equal(normalized.match(/<workspace-time>/g).length,5);
  assert.ok(normalized.includes('Oct 19 06:12 client.py'));
  const f=setup(t),c=f.arm('child',{shell,listing:later});
  await f.arm('parent',{shell,listing}).run();await c.run();assert.equal(c.paid,1);
  for(const change of ['1146','root','rw-rw','Oct 19','client.py','api_docs']){
    const f=setup(t),c=f.arm('child',{shell,listing:later.replace(change,'changed')});
    await f.arm('parent',{shell,listing}).run();
    await assert.rejects(c.run(),/prefix_state_mismatch/);
    assert.equal(c.paid,0);
  }
});
test('only plain foreground listing in public roots, with a complete and successful receipt, is replayable',async t=>{
  const unsafe=['ls /','ls /app/../','ls /app/*','ls -la /app && pwd','ls -la /app\nls /app','ls >file',
    'ls -la /app; true','ls --recursive','ls -i','ls $(pwd)','ls | cat','ls ./other','env ls','./ls /app','cat /app'];
  for(const change of [
    {shell:{...shell,timeoutMs:-1}},{shell:{...shell,timeoutMs:'10000'}},{shell:{...shell,workdir:'/app/..'}},
    ...unsafe.map(command=>({shell:{command}})),
    {shell:{...shell,run_in_background:true}},{shell:{...shell,workdir:'/tmp'}},
    ...[{complete:false},{exitCode:1},{stderr:'failure'},{jobStage:'final'},{command:'ls /testbed'}].map(receipt=>({receipt}))
  ]){
    const f=setup(t);
    await f.arm('parent',{shell,listing,...change}).run();
    assert.equal(existsSync(f.tapePath),false,JSON.stringify(change));
  }
});

test('glob: same path multiset only. No path loss, duplicate removal or warnings',()=>{
  const normal=s=>canonicalObservation('glob',{},s);
  assert.equal(normal('b/z.py\na/x.py\n'),'a/x.py\nb/z.py\n');
  assert.notEqual(normal('b/z.py\na/x.py'),normal('a/x.py'));
  for(const bad of ['b.py\na.py\na.py','b.py\n../a','b\n/s','b\n... output truncated','b.py\n\na.py','b.py\n./a.py']) assert.equal(normal(bad),bad);
});
