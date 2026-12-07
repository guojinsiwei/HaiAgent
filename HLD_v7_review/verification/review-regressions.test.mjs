import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {chmod,mkdtemp,readFile,realpath,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {promisify} from 'node:util';
import {checkerVersion,prepareReviewCheck,priorReadProofs,reviewedFile,reviewGuardError} from '../src/review-workspace.mjs';

async function directory(t) {
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hld-review-test-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  return root;
}

test('RStan invocation pins an existing external temporary checker and detects its disappearance or rewrite',async t=>{
  const root=await directory(t);
  const file=path.join(tmpdir(),path.basename(root)+'.py');
  t.after(()=>rm(file,{force:true}));
  const args={command:'python3 "'+file.replaceAll('\\','/')+'"'};
  const missing=await prepareReviewCheck(root,args);
  assert.equal(missing.missing_entry,true);
  assert.equal(missing.args,undefined);
  await writeFile(file,'import json\nprint(1)');
  const original=await checkerVersion(root,args);
  assert.ok(original);
  await writeFile(file,'import json\nprint(2)');
  assert.notEqual(await checkerVersion(root,args),original);
  await rm(file);
  assert.equal(await checkerVersion(root,args),null);
});

test('SQLite read-only failure is reported as a checker boundary, distinct from SQL errors',()=>{
  assert.match(reviewGuardError({},{exitCode:1,stderr:'sqlite3.OperationalError: attempt to write a readonly database'}),/permission boundary/);
  assert.equal(reviewGuardError({},{exitCode:1,stderr:'sqlite3.OperationalError: no such table: results'}),null);
});

test('reuse requires a checked single file, an unchanged delivery and an independently grounded receipt',async t=>{
  const root=await directory(t),args={command:'cat result.txt'};
  await writeFile(path.join(root,'result.txt'),'42');
  const record={command:args,evidence_id:'E4',passed:true,check_available:true,
    file_proof:{...await reviewedFile(root,args),delivery:'delivery-1'},checker_version:await checkerVersion(root,args),
    basis:{level:'attributed_correctness_basis'}};
  const ctx={evidence:{E4:{}},current:[],deliveryIdentity:'delivery-1'};
  assert.deepEqual((await priorReadProofs(root,[record],ctx)).map(r=>r.evidence_id),['E4']);
  assert.equal((await priorReadProofs(root,[record],{...ctx,deliveryIdentity:'delivery-2'})).length,0);
  assert.equal((await priorReadProofs(root,[{...record,basis:{level:'consistency_only'}}],ctx)).length,0);
  assert.equal(await reviewedFile(root,{command:"python -c 'print(42)'"}),null);
  await writeFile(path.join(root,'result.txt'),'17');
  assert.equal((await priorReadProofs(root,[record],ctx)).length,0);
});

test('a compiler can create sibling outputs while the submitted tree remains read-only',
  {skip:process.platform!=='linux'},async t=>{
    const root=await directory(t),tools=await directory(t);
    await writeFile(path.join(root,'proof.v'),'original');
    const compiler=path.join(tools,'coqc');
    await writeFile(compiler,'#!/bin/sh\nset -e\ncat "$1"\nprintf compiled > proof.glob\ncat proof.glob\n');
    await chmod(compiler,0o755);
    const args={command:'cd '+root+' && coqc proof.v'};
    const plan=await prepareReviewCheck(root,args);
    assert.match(plan.mode,/-build-copy$/);
    t.after(plan.cleanup);
    const {stdout}=await promisify(execFile)('/bin/bash',['-c',plan.args.command],{
      cwd:root,env:{...process.env,PATH:tools+':'+process.env.PATH}});
    assert.equal(stdout,'originalcompiled');
    await assert.rejects(readFile(path.join(root,'proof.glob')),{code:'ENOENT'});
    assert.equal(await readFile(path.join(root,'proof.v'),'utf8'),'original');
});
