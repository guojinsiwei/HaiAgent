import assert from 'node:assert/strict';
import {mkdtemp,realpath,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {missingTemporaryChecker,checkerVersion,prepareReviewCheck,reviewGuardError} from '../src/review-workspace.mjs';
import {reviewCoverage} from '../src/review-policy.mjs';

test('temporary checker identity covers the invoked script and its local imports; external checks execute fresh',async t=>{
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hldcheck')));
  const stem=path.basename(root),base=path.dirname(root);
  const file=path.join(base,stem+'.py'),dependency=path.join(base,stem+'helper.py');
  t.after(async()=>{await rm(root,{recursive:true,force:true});await rm(file,{force:true});await rm(dependency,{force:true});});
  const args={command:'python3 "'+file.replaceAll('\\','/')+'" --input absent.csv'};
  const task='Produce report.csv.';
  assert.equal(await missingTemporaryChecker(root,args,task),true);
  assert.equal(await missingTemporaryChecker(root,args,'Produce '+path.basename(file)+'.'),false);
  assert.equal(await missingTemporaryChecker(root,{command:args.command+' && echo done'},task),false);
  await writeFile(file,'import '+stem+'helper\nprint(1)\n');
  assert.equal(await missingTemporaryChecker(root,args,task),false);
  const first=await checkerVersion(root,args);
  assert.ok(first);
  assert.equal(await checkerVersion(root,args),first);
  await writeFile(dependency,'enabled=True\n');
  const second=await checkerVersion(root,args);
  assert.ok(second);assert.notEqual(second,first);
  await writeFile(file,'print(2)\n');
  assert.notEqual(await checkerVersion(root,args),second);
  const plan=await prepareReviewCheck(root,args,{sandbox:{confine:async argv=>({enforcement:'full',argv})}});
  assert.equal(plan.mode,'dsh-read-only');
  assert.equal(plan.cacheable,false);
  await rm(file);
  assert.equal(await checkerVersion(root,args),null);
});

test('read-only SQLite diagnostics leave integrity and ordinary SQLite errors available for verification',()=>{
  const diagnostic='sqlite3.OperationalError: attempt to write a readonly database';
  assert.match(reviewGuardError({},{exitCode:1,stderr:diagnostic}),/permission boundary/);
  for(const stderr of ['sqlite3.DatabaseError: database disk image is malformed','sqlite3.OperationalError: no such table: checks'])
    assert.equal(reviewGuardError({},{exitCode:1,stderr}),null);
  assert.equal(reviewGuardError({},{exitCode:0,stderr:diagnostic}),null);
});

test('accept feedback identifies specifically which statement lacks a bound and attributed receipt',()=>{
  const catalog=['compile','proof','input','output'].map((quote,i)=>({id:'Q'+(i+1),quote}));
  const task=catalog.map(q=>q.quote).join(' ');
  const receipts=['E41','E42'].map(id=>({evidence_id:id,passed:true,
    basis:{level:'attributed_correctness_basis'},requirement_quotes:['compile','input','output']}));
  const verdict={requirements:catalog.map(q=>q.quote),requirement_evidence:catalog.map(q=>({
    requirement_quote:q.quote,reason:'Public expectation verified',evidence_ids:['E41','E42']}))};
  assert.deepEqual(reviewCoverage(verdict,receipts,task,catalog),{valid:false,missing:['Q2']});
  const bound={...receipts[0],evidence_id:'E43',requirement_quotes:['proof']};
  verdict.requirement_evidence[1].evidence_ids=['E43'];
  assert.deepEqual(reviewCoverage(verdict,[...receipts,bound],task,catalog),{valid:true,missing:[]});
  assert.deepEqual(reviewCoverage(verdict,[...receipts,{...bound,passed:false}],task,catalog),{valid:false,missing:['Q2']});
});
