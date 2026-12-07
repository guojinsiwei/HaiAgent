import assert from 'node:assert/strict';
import test from 'node:test';
import {execFile} from 'node:child_process';
import {mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {promisify} from 'node:util';
import {CriticCache} from '../src/critic-cache.mjs';
import {cacheableReadTarget,prepareReviewCheck,repeatUnavailable,reviewGuardError} from '../src/review-workspace.mjs';
import {checkerUnavailable} from '../src/submission-review.mjs';
import {dependencyState,fingerprint} from '../src/workspace.mjs';
import {verificationKey} from '../src/verification-identity.mjs';
import {verificationReceipt} from '../src/verification-receipt.mjs';

const archive=JSON.parse(await readFile(new URL('critic-archive.json',import.meta.url)));
const observed=row=>({...row, observation_complete:true, execution_identity:{exact_command:true}, command_execution:'failed'});

test('four archived verifier entry failures retain the public requirement without claiming a product defect',()=>{
  for(const {receipt} of archive.missing_checkers){
    const row=observed(receipt);
    const required=receipt.stderr.match(/file ['"]?([^'":\n]+?\.(?:py|v))/i)?.[1];
    assert.ok(required);
    assert.equal(checkerUnavailable(row,'Check the implementation.','/app'),true);
    assert.equal(checkerUnavailable(row,'Deliver '+required+'.','/app'),false);
    assert.equal(checkerUnavailable({...row,stderr:'AssertionError: incorrect answer'},'', '/app'),false);
  }
});

test('archived setup errors retain diagnostics while domain discrepancies remain reviewable',()=>{
  const classify=(stderr,quotes=[],exitCode=1)=>reviewGuardError({mode:'bwrap'},
    {stderr,exitCode,requirement_quotes:quotes});
  assert.match(classify(archive.coq_permission.stderr),/permission boundary/);
  assert.equal(classify(archive.coq_kernel.stderr,[],0),null);
  // The audit retained eleven receipt IDs and one shared stderr fragment.
  assert.equal(archive.pty.receipt_ids.length,11);
  assert.match(classify(archive.pty.diagnostic_fragment),/bare PTY/);
  assert.equal(classify('OSError: out of pty devices',['Diagnose PTY exhaustion.']),null);
  assert.equal(classify('AssertionError: expected a newline'),null);
  assert.equal(classify('PermissionError: [Errno 13] Permission denied: main.py'),null);
  assert.match(classify('    with open("merged.csv", "w") as stream:\nPermissionError: [Errno 13] Permission denied: merged.csv'),/permission boundary/);
  assert.equal(classify(archive.coq_permission.stderr,['Set correct permissions for all outputs.']),null);
  assert.equal(classify('sqlite3.DatabaseError: database disk image is malformed'),null);
});

test('repeated unavailable check requests repair; changed input, checker or explicit remeasurement remains available',()=>{
  const check={arguments:{command:'python check.py'}};
  const prior=[{key:verificationKey(check.arguments),scope:'sha256:first',version:'checker-a'}];
  assert.equal(repeatUnavailable(check,prior,'sha256:first','checker-a'),true);
  assert.equal(repeatUnavailable({...check,fresh:true},prior,'sha256:first','checker-a'),false);
  assert.equal(repeatUnavailable(check,prior,'sha256:second','checker-a'),false);
  assert.equal(repeatUnavailable(check,prior,'sha256:first','checker-b'),false);
  assert.equal(repeatUnavailable({arguments:{command:'python independent.py'}},prior,'sha256:first','checker-a'),false);
  assert.equal(repeatUnavailable(check,prior,'sha256:first',null),false);
});

test('cache is inferred only for a single literal workspace input with a deterministic reader',()=>{
  for(const command of ['cat output','head -n 3 -- output','wc -l output'])
    assert.equal(cacheableReadTarget('/app',{command}),'output');
  for(const command of ['python check.py','cat /etc/passwd','cat a/../b','cat a b','tail -f output',
    'wc -w output','cat output | head','cat "$FILE"','cat -','head -c 7 output','cd /app && cat output'])
    assert.equal(cacheableReadTarget('/app',{command}),null,command);
});

test('guarded local file read reuses its exact receipt; changed bytes, fresh or eviction force a real check',async t=>{
  const root=await mkdtemp(path.join(tmpdir(),'hld-reader-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  await writeFile(path.join(root,'result.txt'),'verified\n');
  const check={arguments:{command:'cat result.txt'},stdout_contains:['verified']};
  const prepared=await prepareReviewCheck(root,check.arguments);
  t.after(()=>prepared.cleanup?.());
  assert.equal(prepared.readTarget,'result.txt');
  assert.ok(prepared.version);assert.ok(prepared.args);
  const shell=process.platform==='win32'?path.join(process.env.ProgramFiles??'C:/Program Files','Git','bin','bash.exe'):'/bin/sh';
  const {stdout,stderr}=await promisify(execFile)(shell,['-c',prepared.args.command],{cwd:root});
  const scope=await fingerprint(root),deps=await dependencyState(root,['result.txt']);
  const row={id:'E1',callId:'kz-critic-check-1',command:prepared.args.command,arguments:prepared.args,
    before:scope,after:scope,clean:true,executed:true,complete:true,exitCode:0,stdout,stderr,guard:prepared.mode,checker_version:prepared.version};
  const task={state:{scope,dependencies:deps,evidence:{E1:row}}};
  const cache=new CriticCache();
  cache.put(check,task,row,prepared,deps['result.txt']);
  const cached=cache.get(check,task,prepared);
  assert.equal(cached?.id,'E1');
  assert.equal(verificationReceipt(check,cached,null,null,{executedArguments:cached.arguments}).passed,true);
  assert.equal(verificationReceipt({...check,stdout_contains:['different']},cached,null,null,{executedArguments:cached.arguments}).passed,false);
  assert.equal(cache.get({...check,fresh:true},task,prepared),null);
  assert.equal(cache.get(check,task,{...prepared,mode:'other'}),null);
  assert.equal(cache.get(check,task,{...prepared,version:'other'}),null);
  assert.equal(cache.get(check,task,{...prepared,readTarget:null}),null);
  delete task.state.evidence.E1;
  assert.equal(cache.get(check,task,prepared),null);
  task.state.evidence.E1=row;
  await writeFile(path.join(root,'result.txt'),'other\n');
  task.state.dependencies=await dependencyState(root,['result.txt']);
  assert.equal(cache.get(check,task,prepared),null);
});
