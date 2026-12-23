import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import http from 'node:http';
import {installFull} from '../src/full-integration.mjs';

test('AppWorld review through the harness consumes a shared critic request before any submission', async t=>{
  const original=process.env.KZ_APPWORLD;
  process.env.KZ_APPWORLD='1';
  t.after(()=>{if(original===undefined)delete process.env.KZ_APPWORLD;else process.env.KZ_APPWORLD=original;});
  const hooks={},events=[];
  let reads=0, modelCalls=0;
  t.mock.method(http,'request',(options,receive)=>{
    assert.equal(options.path,'/health');
    assert.equal(options.method,'GET');
    return Object.assign(new EventEmitter(),{setTimeout(){},end(){
      reads++;
      const res=Object.assign(new EventEmitter(),{statusCode:200});
      receive(res);
      res.emit('data',JSON.stringify({guard:{revision:2,submitted:false,read_only:false}}));
      res.emit('end');
    }});
  });
  const state={route:{provider:'fixture',model:'fixture'},taskGoal:'Set the exact requested sequence.',
    evidence:{E9:{id:'E9',tool:'bash',command:'read',executed:true,exitCode:0,complete:true,stdout:'three entries'}},
    usage:{requests:1,tools:2,roles:{},inputTokens:0,outputTokens:0},roleSerial:0};
  const entry={id:'fixture',full:{config:{criticEnabled:true},state}};
  const ctx={on:(name,cb)=>{hooks[name]=cb;},tools:{register(){},execute(){throw Error('unexpected tool action');}},
    llm:{stream:req=>hooks['llm/stream'](req,async function*(){
      modelCalls++;
      assert.equal(JSON.parse(req.messages[0].content[0].text).stage,'precommit');
      yield {type:'block-end',block:{type:'text',text:JSON.stringify({decision:'inspect',evidence_id:'E9',field:'stdout',
        quote:'three entries',risk:'count alone cannot show order',next_step:'compare ordered identifiers'})}};
      yield {type:'usage',usage:{inputTokens:10,outputTokens:8}};
      yield {type:'finish',reason:{kind:'stop'}};
    })}};
  const full=installFull(ctx,{input:{maxRequests:4,maxTools:10},root:process.cwd(),entries:new Map(),
    persist:(_e,type,row)=>events.push([type,row]),stateFor:()=>entry});
  const call={name:'bash',signal:new AbortController().signal,
    arguments:{command:"python /opt/experiment/client.py <<'PY'\napis.supervisor.complete_task()\nPY"}};
  const deferred=await full.precommit(entry,call);
  assert.equal(deferred.kind,'deny');
  assert.equal(JSON.parse(deferred.reason).executed,false);
  assert.equal(state.usage.requests,2);
  assert.equal(state.usage.roles.critic,1);
  assert.equal(state.usage.tools,2);
  assert.equal(await full.precommit(entry,call),null);
  assert.equal(modelCalls,1);
  assert.equal(reads,2);
  assert.ok(events.some(([name,data])=>name==='critic_precommit'&&data.evidence_id==='E9'));
  state.usage.requests=3;
  assert.equal(await full.precommit(entry,call),null);
  assert.equal(reads,2);
});
