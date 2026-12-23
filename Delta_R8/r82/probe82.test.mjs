import assert from 'node:assert/strict';
import test from 'node:test';
import {prepare,normalize,notice,token,classify,receive} from './probe82.mjs';

function fixture(overrides={}) {
  const trial={tool:'grep',locator:'_do_transform',witness:'_do_transform',basis:'E7',...overrides};
  const q={trial,anchor:'E7',stage:'delivered',revision:4,route:'A',scope:'sha256:abc',
    action:'contrast',contextHash:'1f'.repeat(32),domain:'swegym',rewrite:['grep','script_path']};
  const state={active:'A',revision:4,r7:q},events=[];
  const row={tool:'read',command:'read {"file_path":"/code/x.py"}',executed:true,complete:true,
    before:q.scope,after:q.scope,stdout:'11: def _do_transform(self):',callId:'cid',id:'E8',semanticRoute:'A'};
  const step=(fields={},action={})=>{
    const cur={...row,...fields};
    receive(state,{route:'A',revision:4,callId:cur.callId,...action},cur,(event,x)=>events.push({event,...x}));
  };
  return {trial,q,row,events,step};
}
test('discriminating symbol in read can satisfy grep, raw mentions cannot',()=>{
  const {q,row,step,events}=fixture();
  assert.equal(classify(q,{...row,stdout:'<path>_do_transform</path>'}),'insufficient');
  assert.equal(classify(q,{...row,stdout:'def _do_transform_prefix()'}),'unrelated');
  step();step();
  assert.equal(q.stage,'observed');assert.deepEqual(events.map(x=>x.event),['r82_check','r7_observed']);
  assert.equal(events[1].match,'covered');
});
test('file reads require the intended file and a witness',()=>{
  const {q,row}=fixture({tool:'read',locator:'x.py'});
  assert.equal(classify(q,row),'covered');
  assert.equal(classify(q,{...row,stdout:'def unrelated()'}),'insufficient');
  assert.equal(classify(q,{...row,command:'read {"path":"/code/tx.py"}'}),'unrelated');
});
test('failed, stale, repeated and unrelated calls do not get credit',()=>{
  const {q,row,step,events}=fixture();
  step({id:'E7'});step({jobStage:'background'});step({executed:false});step({},{callId:'other'});
  assert.equal(events.length,0);
  for(const bad of [{exitCode:1},{aborted:true},{failureObserved:true},{complete:false},{timedOut:true}])
    assert.equal(classify(q,{...row,...bad}),'failed');
  const decision={ctx:{}};
  prepare(q,{full:{state:{evidence:{E7:row}}}},decision);
  assert.equal(classify(q,row),'duplicate');
  assert.equal(decision.ctx.recent_actions[0].file,'/code/x.py');
  step({exitCode:1});step();
  assert.equal(events.length,1);assert.equal(q.stage,'delivered');
});
test('bounded fifth action, earlier expiry on changed route, workspace or mutation',()=>{
  for(const n of [4,5]){
    const {step,q}=fixture();
    for(let i=0;i<n;i++)step({callId:'c'+i,id:'E'+(8+i),stdout:'unrelated'});
    step({id:'E'+(8+n)});
    assert.equal(q.stage,n===4?'observed':'unmatched');
  }
  for(const [x,b,stage] of [[{after:'changed'}, {},'workspace_changed'],[{tool:'edit'}, {},'workspace_changed'],
       [{semanticRoute:'B'},{},'route_changed'],[{}, {revision:5},'route_changed']]){
    const {q,step}=fixture();step(x,b);step();assert.equal(q.stage,stage);
  }
});
test('read-only API check binds operation, marker, actual value and context',()=>{
  const {trial,q,row,step}=fixture({tool:'bash',locator:'list_events',witness:'event_id'});
  q.domain='appworld';
  const marker=token(q);
  const cmd="python /opt/experiment/client.py --read-only <<'PY'\nitems=apis.calendar.list_events()\nprint('"+marker+"', items[0].event_id)\nPY";
  const api={...row,tool:'bash',command:cmd,stdout:marker+' 7'};
  assert.equal(classify(q,api),'labelled');
  assert.match(notice(q,trial),new RegExp(marker));
  for(const bad of [{stdout:'7'},{stdout:marker},{command:cmd.replace(' --read-only','')},
    {command:cmd.replace('list_events','list_items')},{command:cmd.replace('items[0].event_id',"'event_id'")},
    {command:cmd.replace(marker,'other')},{exitCode:1}])
    assert.notEqual(classify(q,{...api,...bad}),'labelled');
  step({...api,command:cmd.replace(' --read-only','')});assert.equal(q.stage,'mutable_cell');
});
test('reject invalid or generic targets and script paths',()=>{
  const {q,trial}=fixture({tool:'bash',locator:'apis.calendar.list_events',witness:'event_id'});
  q.domain='appworld';
  assert.equal(normalize(trial,q).locator,'list_events');
  for(const bad of [{witness:'password'},{witness:undefined},{locator:'/app/check.py'},{locator:'python'},
                    {tool:'write'},{tool:'read',locator:'../x.py'}])
    assert.equal(normalize({...trial,...bad},q).abstain,true);
});
