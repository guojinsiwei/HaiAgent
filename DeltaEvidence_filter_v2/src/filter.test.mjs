import test from 'node:test';
import assert from 'node:assert/strict';
import {createFilter, checked, makePolicy} from './filter.mjs';
import {baselineView} from './baseline.mjs';
import {profileRun, learnPolicy, assessPolicy} from './learning.mjs';

const hostA='lab-a', hostB='lab-b';
const source = (stdout, id='E1')=>({id,tool:'read',category:'read',stdout,stderr:'',exitCode:0,complete:true});
function run(host, taskId, receipts, nextText) {
  return {host,taskId,steps:[{inputText:'inspect directory',nextText,receipts}]};
}
const visible='visible_meta.csv', file='tables/region_report.csv', symbol='sensorIndexValue';

test('a generic fold cannot pass as a host-specific improvement; independent extra evidence can',()=>{
  const same=makePolicy(hostA,{inspect:'fold'},[]);
  const held=['v1','v2'].map(id=>clipped(hostA,id));
  assert.equal(assessPolicy(same,held).accepted,false);
  const specific=learnPolicy(hostA,['t1','t2'].map(id=>clipped(hostA,id)));
  const approved=assessPolicy(specific,held);
  assert.equal(approved.comparisons.full.gainTasks,2);
  assert.equal(approved.comparisons.fold.gainTasks,2);
  assert.equal(approved.accepted,true);
  const expensive=text=>Buffer.byteLength(text)+(text.includes('additional excerpts')?2000:0);
  assert.equal(assessPolicy(specific,held,null,expensive).accepted,false);
});
function clipped(host,taskId,next=file,id='E1') {
  const padding=Array.from({length:45},(_,i)=>'sample '+i+' | '+('data '.repeat(8))).join('\n');
  const text = [visible,padding,'refer to '+file,'symbol '+symbol,padding].join('\n');
  return run(host,taskId,[source(text,id)],[visible,next].join('\n'));
}
function short(host,taskId) {
  const text = Array.from({length:22},(_,i)=>'regular sample '+i+' '+('x'.repeat(32))).join('\n')+'\n'+visible;
  return run(host,taskId,[source(text)],visible);
}
function deliver(host,policy,receipt,{swap=false,id='never-seen'}={}) {
  const f=createFilter({host,policy,trial:true,allowTransfer:swap,taskId:id});
  const rawFrame=f.observe([receipt]);
  return {f,rawFrame,row:JSON.parse(rawFrame).rows[0]};
}

test('profile prices serialized wire rows, including original-view hashes and projected text',()=>{
  const sample=clipped(hostA,'a'), observed=new Set();
  const price=text=>(observed.add(text),11+Buffer.byteLength(text));
  const [stat]=profileRun(sample,price).rows;
  for (const mode of ['full','outline','windows','fold+paths','fold+symbols']) {
    const local=makePolicy(hostA,{inspect:mode},[]);
    const {row}=deliver(hostA,local,sample.steps[0].receipts[0]);
    const actual=JSON.stringify(row);
    assert.ok(observed.has(actual),mode);
    assert.equal(stat.variants[mode].cost,11+Buffer.byteLength(actual),mode);
  }
  const p=makePolicy(hostA,{inspect:'fold+paths'},[]),{row}=deliver(hostA,p,sample.steps[0].receipts[0]);
  assert.match(row.view,/^[0-9a-f]{16}$/u);
  assert.equal(stat.variants.full.newHits,1);
  assert.equal(stat.variants['fold+paths'].newHits,2);
  assert.equal(stat.variants['fold+paths'].lostAny,0);
  assert.throws(()=>profileRun(sample,()=>NaN),/cost/);
});

test('supplement learns only from repeated gains on different tasks and accounts for wire penalty',()=>{
  const a=clipped(hostA,'a'), b=clipped(hostA,'b');
  const best=learnPolicy(hostA,[a,b]);
  assert.equal(best.rules.inspect,'fold+paths');
  assert.notEqual(learnPolicy(hostA,[a]).rules.inspect,'fold+paths');
  assert.notEqual(learnPolicy(hostA,[a,clipped(hostA,'b',visible)]).rules.inspect,'fold+paths');
  const plusPenalty=text=>Buffer.byteLength(text)+(text.includes('additional excerpts')?2000:0);
  assert.notEqual(learnPolicy(hostA,[a,b],null,plusPenalty).rules.inspect,'fold+paths');
  assert.throws(()=>learnPolicy(hostA,[a,a]),/overlap|uplicate/);
  assert.throws(()=>learnPolicy(hostA,[a,clipped(hostB,'foreign')]),/host/);
});

test('two host policies give different evidence on identical unseen receipts, without future inputs',()=>{
  const a=learnPolicy(hostA,['x','y'].map(id=>clipped(hostA,id,file)));
  const b=learnPolicy(hostB,['x','y'].map(id=>clipped(hostB,id,symbol)));
  assert.equal(b.rules.inspect,'fold+symbols');
  const receipt=clipped(hostA,'held').steps[0].receipts[0];
  const fixed=baselineView(receipt);
  assert.ok(!fixed.stdout.includes(file) && !fixed.stdout.includes(symbol));
  const own=deliver(hostA,a,receipt);
  assert.throws(()=>deliver(hostA,b,receipt),/admitted/);
  const other=deliver(hostA,b,receipt,{swap:true});
  assert.ok(own.row.stdout.includes(file) && !own.row.stdout.includes(symbol));
  assert.ok(other.row.stdout.includes(symbol) && !other.row.stdout.includes(file));
  const enriched={...receipt,nextText:symbol,reward:0,score:0};
  assert.equal(own.rawFrame,deliver(hostA,a,enriched).rawFrame);
  assert.equal(JSON.parse(other.f.recall('E1').text).stdout,receipt.stdout);
  assert.ok(!JSON.stringify(a).includes(file));
  assert.ok(!JSON.stringify(b).includes(symbol));
});

test('active snapshots remain pinned, candidate trials and historical splits are separated',()=>{
  const active=makePolicy(hostA,{inspect:'fold+paths'},['train'],{stage:'active',validatedOn:['v1']});
  const candidate=makePolicy(hostA,{inspect:'fold+paths'},['train']);
  assert.throws(()=>createFilter({host:hostA,policy:candidate,taskId:'new'}),/admitted/);
  for(const taskId of ['train','v1',{},42,'  ']) {
    assert.throws(()=>createFilter({host:hostA,policy:active,taskId}),/task identity/);
  }
  assert.throws(()=>checked({...active,rules:{inspect:'full'}}),/digest/);
  const pinned=createFilter({host:hostA,policy:active,taskId:'new'});
  active.rules.inspect='full';
  const raw=clipped(hostA,'new').steps[0].receipts;
  assert.ok(JSON.parse(pinned.observe(raw)).rows[0].stdout.includes(file));
});

test('replay gate admits supported cost improvement, excludes previously used task IDs across generations',()=>{
  const parentless=learnPolicy(hostA,[short(hostA,'t1'),short(hostA,'t2')]);
  const held=[short(hostA,'v1'),short(hostA,'v2')];
  assert.equal(assessPolicy(parentless,held.slice(0,1)).accepted,false);
  const result=assessPolicy(parentless,held);
  assert.equal(result.accepted,true);
  assert.ok(result.candidateBytes < result.baselineBytes);
  const active=result.active;
  assert.deepEqual(active.validatedOn,['v1','v2']);
  const next=learnPolicy(hostA,[short(hostA,'t3'),short(hostA,'t4')],active);
  assert.equal(next.parent,active.id);
  assert.deepEqual(next.trainedOn,['t1','t2','t3','t4']);
  assert.deepEqual(next.validatedOn,['v1','v2']);
  for(const id of ['t1','v1']) {
    assert.throws(()=>learnPolicy(hostA,[short(hostA,id)],active),/overlap/);
    assert.throws(()=>assessPolicy(next,[short(hostA,id)],active),/overlap/);
  }
  for(const runs of [[held[0],held[0]],[short(hostB,'foreign')]]) {
    assert.throws(()=>assessPolicy(parentless,runs),/overlap|host/);
  }
  const damaged=makePolicy(hostA,next.rules,['t2','t3'],{parent:active.id});
  assert.throws(()=>assessPolicy(damaged,[],active),/lineage/);
});

test('an attractive shorter candidate is rejected when a held-out native operation reuses a deleted value',()=>{
  const candidate=makePolicy(hostA,{inspect:'outline'},['train-a','train-b']);
  const lines=Array.from({length:20},(_,i)=>'export function record'+i+'() { return '+('alpha + '.repeat(4))+' beta; }');
  lines[10]='context '.repeat(20)+'phaseMemoValue';
  lines[0]+=' '+visible;
  const raw=source(lines.join('\n'));
  const held=['other-a','other-b'].map(id=>run(hostA,id,[raw],visible+' phaseMemoValue'));
  const {row}=deliver(hostA,candidate,raw);
  assert.ok(!row.stdout.includes('phaseMemoValue'));
  const observed=assessPolicy(candidate,held);
  assert.ok(observed.candidateBytes<observed.baselineBytes);
  assert.ok(observed.lost>=2);
  assert.equal(observed.accepted,false);
});
