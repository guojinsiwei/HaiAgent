import assert from 'node:assert/strict';
import test from 'node:test';
import {encodePanelUpdate, panelMessage} from '../src/panel-updates.mjs';

const staticSection = 'observation with a quoted string "example" and {{literal}} '.repeat(32);
const panel = n => JSON.stringify({task:staticSection, subgoals:{active:'g2'}, evidence:[{id:'E'+n}]});
function fixture(){
  let seq=0;
  const events=new Map();
  const make=input=>({role:'user',id:'message-'+ ++seq,...input});
  const session={surface:{nodes:[]},eventAt:n=>events.get(n)};
  const entry={agent:{session}};
  const send=text=>{
    const message=panelMessage(entry,text,make);
    if(message) {
      events.set(seq,{type:'user/message',data:message});
      session.surface.nodes.push(seq);
    }
    return message;
  };
  return {session,send,entry,make};
}

test('top-level delta exactly reconstructs changes, deletions and nested replacements',()=>{
  const before={stable:staticSection,facts:[1,2],previous:1,active:{old:'remove this field'}};
  const after={stable:staticSection,facts:[],added:null,active:{new:'new value'}};
  const update=encodePanelUpdate(JSON.stringify(before),JSON.stringify(after));
  assert.equal(update.kind,'delta');
  const {remove,replace}=JSON.parse(update.text);
  const decoded={...before,...replace};
  for(const key of remove)delete decoded[key];
  assert.deepEqual(decoded,after);
  assert.equal(encodePanelUpdate(panel(1),panel(1)).kind,'unchanged');
  assert.equal(encodePanelUpdate('{}','{"changed":true}').kind,'full');
});

test('bounded delta chain retains the full source and refreshes independently',()=>{
  const {send,entry}=fixture();
  assert.equal(send(panel(1)).source.summary,'Full KZ panel');
  for(let n=2;n<=6;n++)assert.equal(send(panel(n)).source.summary,'KZ panel changes');
  assert.equal(send(panel(6)),null);
  assert.equal(entry.panelChain.ids.length,6);
  assert.equal(send(panel(7)).source.summary,'Full KZ panel');
  assert.equal(entry.panelChain.ids.length,1);
});

test('removing a base, removing an intermediate patch or resuming forces a full snapshot',()=>{
  for(const missing of [0,1,2]) {
    const {send,session}=fixture();
    for(let n=1;n<=3;n++)send(panel(n));
    session.surface.nodes.splice(missing,1);
    assert.equal(send(panel(3)).source.summary,'Full KZ panel');
  }
  const {session,make,send}=fixture();
  send(panel(1));
  const fresh=panelMessage({agent:{session}},panel(1),make);
  assert.equal(fresh.source.summary,'Full KZ panel');
});

test('a noncommitted proposal or a different session cannot authorize a delta',()=>{
  const {entry,make,send}=fixture();
  send(panel(1));
  assert.equal(panelMessage(entry,panel(2),make).source.summary,'KZ panel changes');
  assert.equal(panelMessage(entry,panel(3),make).source.summary,'Full KZ panel');
  const other=fixture();
  assert.equal(other.send(panel(3)).source.summary,'Full KZ panel');
});

const receipt=n=>({id:'E'+n,command:'check '+n,stdout:staticSection,stderr:'',complete:true,exitCode:0});
const withEvidence=rows=>JSON.stringify({task:staticSection,evidence:rows});

test('the evidence window references an exact ordered suffix and includes the new failure verbatim',()=>{
  const previous=[receipt(1),receipt(3),receipt(4)];
  const failure={...receipt(6),stdout:'',stderr:'different output',complete:false,exitCode:2};
  const current=[previous[1],previous[2],failure];
  const {send,session}=fixture();
  send(withEvidence(previous));
  const message=send(withEvidence(current));
  const text=message.content[0].text;
  assert.match(text,/keep only the listed previous evidence IDs in order/);
  const delta=JSON.parse(text.slice(text.indexOf('\n')+1));
  assert.equal(Object.hasOwn(delta.replace,'evidence'),false);
  assert.deepEqual(delta.evidence_window,{keep:['E3','E4'],append:[failure]});
  assert.deepEqual([...delta.evidence_window.keep.map(id=>previous.find(row=>row.id===id)),
    ...delta.evidence_window.append],current);
  session.surface.nodes.shift();
  assert.equal(send(withEvidence(current)).source.summary,'Full KZ panel');
});

test('evidence with revised rows, reordered IDs, duplicate IDs or no appended row falls back',()=>{
  const rows=[receipt(1),receipt(2),receipt(3)];
  for(const next of [
    [{...rows[1],complete:false},rows[2],receipt(4)],
    [rows[1],{...rows[2],stderr:'changed'},receipt(4)],
    [rows[2],rows[1],receipt(4)],
    [rows[2],rows[2],receipt(4)],
    [rows[2],{...receipt(4),id:'E04'}],
    [rows[2],{...receipt(4),id:'E9007199254740993'}],
    [rows[1],rows[2]],
    [receipt(7)]
  ]) {
    const encoded=encodePanelUpdate(withEvidence(rows),withEvidence(next));
    assert.equal(encoded.evidenceWindow,undefined);
    const data=JSON.parse(encoded.text);
    assert.deepEqual((data.replace??data).evidence,next);
  }
});

test('small matching rows remain inline when the reference would cost more',()=>{
  const before=withEvidence([{id:'E1'},{id:'E2'}]);
  const after=withEvidence([{id:'E2'},{id:'E3'}]);
  const encoded=encodePanelUpdate(before,after);
  assert.equal(encoded.kind,'delta');
  assert.equal(encoded.evidenceWindow,undefined);
});

function solvingPanel(executions, evidence=[]) {
  return {task:staticSection,evidence,semantic_planner:{
    enabled:true,phase:'solving',pending:null,last_error:'',
    active_route:{id:'D3',executions,hypothesis:staticSection,steps:['Run the public check'],
      progress_signal:'The public check accepts the new artifact.',
      abandon_when:'The same failure occurs after changing the producer.'},
    alternatives:[{id:'D2',status:'ready'}],window:{size:2,capacity:4},metrics:{switches:1}
  }};
}

test('same-route action counter and ordered receipts can advance together and both reconstruct',()=>{
  const before=solvingPanel(7,[receipt(1),receipt(2)]);
  const after=solvingPanel(9,[receipt(2),receipt(4)]);
  const {send,session}=fixture();
  send(JSON.stringify(before));
  const text=send(JSON.stringify(after)).content[0].text;
  const patch=JSON.parse(text.slice(text.indexOf('\n')+1));
  assert.ok(!Object.hasOwn(patch.replace,'semantic_planner'));
  assert.deepEqual(patch.route_progress,{id:'D3',executions:9,
    progress_signal:after.semantic_planner.active_route.progress_signal,
    abandon_when:after.semantic_planner.active_route.abandon_when});
  assert.match(text,/counts dispatched actions/);
  assert.deepEqual(patch.evidence_window,{keep:['E2'],append:[receipt(4)]});
  const restored=structuredClone(before);
  restored.evidence=[restored.evidence[1],...patch.evidence_window.append];
  restored.semantic_planner.active_route.executions=patch.route_progress.executions;
  assert.deepEqual(restored,after);
  session.surface.nodes.shift();
  assert.equal(send(JSON.stringify(after)).source.summary,'Full KZ panel');
});

test('switches, pending work, changed evidence or criteria, and reversed counters send the whole planner',()=>{
  const before=solvingPanel(3);
  for(const change of [
    s=>{s.active_route.id='D4';},
    s=>{s.active_route.hypothesis='An independent cause';},
    s=>{s.active_route.progress_signal='A stronger public check';},
    s=>{s.active_route.abandon_when='The independent counterexample is confirmed';},
    s=>{s.active_route.executions=2;},
    s=>{s.active_route.memory_use=['M1'];},
    s=>{s.pending={kind:'route_window',evidence_ids:['E7']};},
    s=>{s.alternatives[0].status='stalled';},
    s=>{s.window.evicted=['D2'];},
    s=>{s.last_error='planner unavailable';},
    s=>{s.future_field={counterexample:'E8'};}
  ]) {
    const after=solvingPanel(4);
    change(after.semantic_planner);
    const update=encodePanelUpdate(JSON.stringify(before),JSON.stringify(after));
    const body=JSON.parse(update.text);
    assert.equal(body.route_progress,undefined);
    assert.deepEqual((body.replace??body).semantic_planner,after.semantic_planner);
  }
  const pending=solvingPanel(8);
  pending.semantic_planner.pending={kind:'stalled',evidence_ids:['E9']};
  const next=structuredClone(pending);
  next.semantic_planner.active_route.executions++;
  const patch=JSON.parse(encodePanelUpdate(JSON.stringify(pending),JSON.stringify(next)).text);
  assert.equal(patch.route_progress,undefined);
  assert.deepEqual((patch.replace??patch).semantic_planner,next.semantic_planner);
});
