import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp,realpath,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {exampleBuildOutputs,submissionPaths} from '../src/submission-review.mjs';
import {missingTemporaryChecker,reviewGuardError} from '../src/review-workspace.mjs';

test('single-file contract distinguishes the public source from a compiler byproduct',()=>{
  const root=path.resolve('sandbox');
  const goal='Write me a single file in demo/example.src.c which implements the interface.\n'+
    '`gcc demo/example.src.c -o demo/driver && demo/driver N`';
  const files=submissionPaths(goal,root);
  assert.deepEqual(files,['demo/example.src.c']);
  assert.deepEqual(exampleBuildOutputs(goal,root,files),['demo/driver']);
  for(const modified of [goal.replace('a single file','a program'),goal.replace('-o demo/driver','-o elsewhere/driver'),
      goal.replace('gcc demo/example.src.c','gcc unrelated.c')]) {
    assert.deepEqual(exampleBuildOutputs(modified,root,files),[]);
  }
});

test('reject an invented workspace checker for a new obligation, preserve existing or required scripts',async t=>{
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hld-check-plan-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const args={command:'cd . && python3 independently_check.py'};
  const issue={newObligation:true};
  assert.equal(await missingTemporaryChecker(root,args,'Compile the project.',issue),true);
  assert.equal(await missingTemporaryChecker(root,args,'Write independently_check.py.',issue),false);
  assert.equal(await missingTemporaryChecker(root,args,'Compile the project.'),false);
  await writeFile(path.join(root,'independently_check.py'),'pass');
  assert.equal(await missingTemporaryChecker(root,args,'Compile the project.',issue),false);
  assert.match(reviewGuardError({},{exitCode:1,stderr:"FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp']"}),/temporary storage/);
});
