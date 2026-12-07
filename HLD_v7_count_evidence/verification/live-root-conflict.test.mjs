import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {installFull} from '../src/full-integration.mjs';
import {deliveryRootCheck} from '../src/public-input-basis.mjs';
import {dependencyState} from '../src/workspace.mjs';

const task=JSON.parse(await readFile(new URL('./decision-snippets/e60-artifact.json',import.meta.url))).public_task;
const file='learned_dag.csv';
// E16 (current run) and E20 (passing V7). Linux file mode + content
// reconstruct the historical dependency fingerprints, including line endings.
const saved=[
  ['to,from\nU,Y\nU,R\nU,D\nU,M\nY,D\nR,M\n','f17721099dc65f1b2f3f1de61ba99e30120fa5fb295131f57d275985c4a9de77'],
  ['to,from\r\nD,U\r\nD,Y\r\nM,R\r\nM,U\r\nR,U\r\nY,U\r\n','a7529e6ef8ff31ee79943cb3a046391a3f10aa11da5327c38d68056b5d8e08c1']
];

test('swapping the archived data columns reproduces both directed edge sets of the passing trial',()=>{
  const intervened=[
    ['to,from\nU,R\nU,D\nU,M\nY,D\nR,M\n','75e872a875b192fbee0e28f781dacd43d957942ac8af39d25c2f08f3cb48dc6a'],
    ['to,from\r\nD,U\r\nD,Y\r\nM,R\r\nM,U\r\nR,U\r\n','49173ba49e4547d15c830590d2e5ba74753201a8c1185590ef86359c2dff6224']
  ];
  for(const pair of [saved,intervened]) {
    const [failed,passing]=pair.map(([bytes,hash])=>{
      assert.equal(createHash('sha256').update('33188').update(bytes).digest('hex'),hash);
      return bytes.trimEnd().split(/\r?\n/u).slice(1).sort();
    });
    assert.notDeepEqual(failed,passing);
    assert.deepEqual(failed.map(row=>row.split(',').reverse().join(',')).sort(),passing);
  }
});

test('normal refresh publishes the real E16 contradiction before any subgoal, then clears it for the passing V7 bytes',async t=>{
  const work=await mkdtemp(path.join(tmpdir(),'hld-public-graph-'));
  t.after(()=>rm(work,{recursive:true,force:true}));
  const entry={full:new FullTask({workspace:work})}, events=[];
  const runtime=installFull({on(){},tools:{register(){}}},{
    root:work,input:{snapshot:{maxFiles:0}},persist:(_e,event)=>events.push(event)});
  entry.full.state.taskGoal=task.replaceAll('/app/','');
  for(const [i,[csv,sha]] of saved.entries()) {
    assert.equal(createHash('sha256').update('33188').update(csv).digest('hex'),sha);
    await writeFile(path.join(work,file),csv);
    await runtime.refresh(entry);
    assert.match(entry.full.state.scope,/^unknown/u);
    const view=entry.full.panel(new Policy({})).result;
    if(i===0) {
      assert.deepEqual(view.delivery.root_conflict.observed,{from:'Y',to:'U'});
      assert.equal(view.delivery.root_conflict.requirement,'U has no parents');
      assert.equal(view.delivery.root_conflict.path,file);
      assert.equal(view.delivery.root_conflict.fingerprint,entry.full.state.dependencies[file]);
      await runtime.refresh(entry);
    } else assert.equal(view.delivery.root_conflict,undefined);
  }
  assert.equal(events.filter(name=>name==='public_root_conflict').length,1);
  assert.equal(entry.full.state.usage.requests,0);
});

test('the live check accepts a named parent/child schema and leaves ambiguous assignments alone',async t=>{
  const work=await mkdtemp(path.join(tmpdir(),'hld-other-graph-'));
  t.after(()=>rm(work,{recursive:true,force:true}));
  const inspect=deliveryRootCheck(work);
  const task='Recover the graph from raw.csv. Save the graph to export.csv. Origin has no incoming edges.';
  await writeFile(path.join(work,'export.csv'),'child,parent\nOrigin,Leaf\n');
  const deps=await dependencyState(work,['export.csv']),requested=['export.csv'];
  assert.deepEqual((await inspect(task,requested,deps)).observed,{parent:'Leaf',child:'Origin'});
  assert.equal(await inspect(task,requested,{}),null);
  for(const edited of [task+' Leaf is the root.',task.replace('Origin has','Assume hypothetically that Origin has'),
    task.replace('Save the graph','Save the intervened graph'),task.replace('graph','histogram')])
    assert.equal(await inspect(edited,requested,deps),null,edited);
});
