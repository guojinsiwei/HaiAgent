import assert from 'node:assert/strict';
import test from 'node:test';
import {reviewEvidence} from '../src/appworld-review.mjs';
import {reviewEvidence as previous} from '../../HLD_v7_iteration/src/appworld-review.mjs';

test('CLI review sends one exact copy of identical shell text and retains distinct invocations',()=>{
  const evidence={};
  for(const [i,tool,command,args] of [
    [1,'bash','python check.py',{command:'python check.py',workdir:'/app',description:'Compare outputs'}],
    [2,'bash','wrapped node check.cjs',{command:'node check.cjs'}],
    [3,'read','read target',{path:'target'}],
  ])evidence['E'+i]={id:'E'+i,tool,command,arguments:args,complete:true,stdout:'raw output'};
  const state={evidence};
  const parent=previous(state),current=reviewEvidence(state);
  const restored=current.map(r=>({...r,command:r.command??r.arguments.command}));
  assert.deepEqual(restored,parent);
  assert.ok(!Object.hasOwn(current[2],'command'));
  assert.deepEqual(current.slice(0,2),parent.slice(0,2));
});
