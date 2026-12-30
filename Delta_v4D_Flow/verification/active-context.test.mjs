import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {Session} from '@deepseek-ai/dsh-session';
import {createAssistantMessage,createToolResultMessage,createUserMessage} from '@deepseek-ai/dsh-llm';
import {retireDeliveredReceipts,retireArchivedCommands} from '../src/receipt-history.mjs';

async function fixture(t) {
  const dir=await mkdtempDisposable(path.join(tmpdir(),'v4-receipts-'));
  t.after(()=>dir.remove());
  for (let n=1;n<=12;n++) await writeFile(path.join(dir.path,'E'+n+'.json'), '{}');
  const state={scope:'sha256:A', evidence:{},dependencies:{}};
  const entry={rawDir:dir.path,full:{state},agent:{session:Session.create('case')}};
  const tick=()=>retireDeliveredReceipts(entry);
  const texts=()=>entry.agent.session.deriveMessages().filter(m=>m.role==='tool').map(m=>m.content[0].text);
  let step=0;
  function next(tool,args={},text='',interrupted=false) {
    const session=entry.agent.session;
    const callId='c'+(++step);
    const command={name:tool,id:callId,arguments:JSON.stringify(args)};
    const content=tool?[{type:'tool-call',...command}]:[{type:'text',text:'Review.'}];
    const message=createAssistantMessage({source:{provider:'fixture',model:'fixture'},content});
    session.append('assistant/message',{turn:1,step,stream:[],message,interrupted},{surfaceOp:'append'});
    if (tool) {
      const call=session.append('tool/call',{turn:1,step,name:tool,callId,arguments:command.arguments});
      const msg=createToolResultMessage({callId,isError:false,content:[{type:'text',text}]});
      if (tool!=='kz_history') {
        const id='E'+step;
        state.evidence[id]={id,tool,callId,turn:session.seq,before:state.scope,after:state.scope,
          rawRef:'native DSH call '+callId,observedTargets:['file'],dependenciesAfter:{file:'file:old'}};
      }
      session.append('tool/result',{turn:1,step,message:msg},{surfaceOp:'append',sourceEventSeqs:[call.seq]});
    }
    tick();
  }
  return {entry,state,next,texts,tick};
}

test('old single-command receipts collapse as a complete pair and survive restore',async t=>{
  const {entry,state,next}=await fixture(t);
  const command='cat '+ 'a'.repeat(1200);
  entry.solverFlow=true;
  next('bash',{command},'result'.repeat(100));
  const row=Object.assign(state.evidence.E1,{command,complete:true,executed:true,exitCode:0});
  await writeFile(path.join(entry.rawDir,'E1.json'),JSON.stringify({evidence:row}));
  const apply=()=>retireArchivedCommands(entry,createUserMessage);
  next();next();next();
  assert.equal(apply(),undefined);
  next();
  for (const h of [{complete:false},{exitCode:1},{jobStage:'launch'},{suspect:true},{command:'different'}]) {
    state.evidence.E1={...row,...h};
    assert.equal(apply(),undefined);
  }
  state.evidence.E1=row;
  assert.equal(apply().rounds,1);
  const session=entry.agent.session;
  const restored=Session.create(session.id,session.snapshotEvents(),session.header,session.inheritedEventCount);
  const msgs=restored.deriveMessages();
  assert.equal(msgs.length,5);
  assert.equal(msgs[0].source.kind,'kz-action-index');
  assert.match(msgs[0].content[0].text,/E1/);
  assert.equal(JSON.parse(restored.eventAt(0).data.message.content[0].arguments).command,command);
  assert.equal(apply(),undefined);
});

test('raw page and selected stream keep separate identities and exact archive pointers',async t=>{
  const {next,texts}=await fixture(t);
  const raw='raw '.repeat(110), stream='stream '.repeat(120);
  next('kz_history',{id:'E1'},raw);
  next('kz_history',{id:'E1',field:'stdout'},stream);
  next();
  assert.deepEqual(texts(),[raw,stream]);
  next();next();next();next();
  assert.doesNotMatch(texts()[0],/field/);
  assert.match(texts()[1],/"field":"stdout"/);
});

test('two comparable archive pages survive together across decisions and a DSH restore',async t=>{
  const {entry,next,texts,tick}=await fixture(t);
  const a='E7 '+ 'a'.repeat(9027),b='E8 '+ 'b'.repeat(8992);
  next('kz_history',{id:'E7',limit:7000},a);
  next('kz_history',{id:'E8',offset:8000},b);
  assert.deepEqual(texts(),[a,b]);
  const prior=entry.agent.session;
  entry.agent.session=Session.create(prior.id,prior.snapshotEvents(),prior.header,prior.inheritedEventCount);
  tick(); next(null,{},'',true);next();next();
  assert.deepEqual(texts(),[a,b]);
  next();
  assert.match(texts()[0],/"id":"E7","offset":0,"limit":7000/);
  assert.equal(texts()[1],b);
  next();
  assert.match(texts()[1],/"id":"E8","offset":8000/);
});

test('newest copies win, including same page with a new size, without mutating raw events',async t=>{
  const {next,texts,entry}=await fixture(t);
  const body='a'.repeat(250);
  next('kz_history',{id:'E7',limit:250},body);
  const original=entry.agent.session.surface.nodes.at(-1);
  next('kz_history',{id:'E7',limit:500},body.repeat(2));
  next('kz_history',{id:'E7',offset:500},'b'.repeat(500));
  assert.match(texts()[0],/Archived receipt E7/);
  assert.deepEqual(texts().slice(1),[body.repeat(2),'b'.repeat(500)]);
  assert.equal(entry.agent.session.eventAt(original).data.message.content[0].text,body);
});

test('bounds retained text, delivers oversized pages once and never retires interrupted input',async t=>{
  const {next,texts}=await fixture(t);
  const large='z'.repeat(15000);
  next('read',{file_path:'one'},large);
  next('read',{file_path:'two'},'a'.repeat(9000));
  assert.match(texts()[0],/Archived receipt E1/);
  next('read',{file_path:'three'},large.repeat(2));
  assert.match(texts()[1],/Archived receipt E2/);
  next(null,{},'',true);
  assert.equal(texts()[2],large.repeat(2));
  next();
  assert.match(texts()[2],/Archived receipt E3/);
});

test('a fork never rewrites inherited tools or spends its window on matching parent IDs',async t=>{
  const {entry,next,texts}=await fixture(t);
  next('kz_history',{id:'E1'},'a'.repeat(9000));
  const parent=entry.agent.session;
  const inherited=parent.snapshotEvents();
  entry.agent.session=Session.create('child',inherited,{...parent.header,id:'child',isSeeded:true},inherited.length);
  next('kz_history',{id:'E1'},'b'.repeat(9000));
  next('kz_history',{id:'E2'},'c'.repeat(9000));
  assert.deepEqual(texts().map(x=>x[0]),['a','b','c']);
  next('bash',{},'check');
  assert.deepEqual(texts().map(x=>x[0]),['a','A','A','c']);
  assert.equal(parent.seq,inherited.length);
});

test('active file reads retire on scope or file changes and before post-mutation decisions',async t=>{
  const {state,next,texts}=await fixture(t);
  next('read',{file_path:'one'},'a'.repeat(3000));
  next('read',{file_path:'two'},'b'.repeat(2000));
  assert.equal(texts()[0].length,3000);
  state.dependencies.file='file:new';
  next();
  assert.ok(texts().every(s=>s.startsWith('Archived receipt')));
  state.dependencies={};
  next('read',{file_path:'one'},'c'.repeat(3000));
  state.scope='sha256:B';
  next();
  assert.match(texts()[2],/Archived receipt E4/);
  next('kz_history',{id:'E3'},'d'.repeat(1000));
  next('edit',{file_path:'one'},'done');
  assert.match(texts()[3],/Archived receipt E3/);
});

test('a malformed page, search or context never becomes an invented archive reference',async t=>{
  const {next,texts}=await fixture(t);
  for (const args of [{id:'context'}, {id:'E7',query:'term'}, {id:'E8',offset:-2}]) next('kz_history',args,'data'.repeat(100));
  next('bash',{},'ok');
  assert.ok(texts().slice(0,3).every(x=>x==='data'.repeat(100)));
});

test('the two receipts in the recorded 27-call comparison stay visible together without duplicate copies',async t=>{
  // AppWorld job 89e5d56df4d8f0e69e29, steps 13..39. Replay the recorded
  // offsets and page sizes, not the original user-facing contents.
  const {next,texts}=await fixture(t);
  const pages={E7:'7'.repeat(9030),E8:'8'.repeat(8995)};
  for (let i=0;i<27;i++) {
    const id=i%2?'E8':'E7';
    if(i>=2) assert.ok(texts().includes(pages[id]),'previous page still visible at step '+(13+i));
    next('kz_history',{id,offset:0},pages[id]);
    if(i) assert.deepEqual(texts().filter(s=>!s.startsWith('Archived receipt')).sort(),[pages.E7,pages.E8]);
  }
});
