import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {mkdtemp,mkdir,readFile,realpath,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {promisify} from 'node:util';
import {checkerVersion,prepareReviewCheck,reviewGuardError} from '../src/review-workspace.mjs';

async function fixture(t) {
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hld-guard-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  return root;
}

test('checker pins the invoked script and directly imported local checker helpers across literal cd',async t=>{
  const root=await fixture(t);
  await mkdir(path.join(root,'check'));
  const command={command:'cd check && node verify.cjs'};
  const write=(file,src)=>writeFile(path.join(root,'check',file),src);
  await write('verify.cjs',"require('./oracle.cjs')");await write('oracle.cjs','exports.answer=42;');
  const before=await checkerVersion(root,command);
  assert.ok(before);
  await write('oracle.cjs','exports.answer=17;');
  const editedHelper=await checkerVersion(root,command);
  assert.notEqual(editedHelper,before);
  await write('verify.cjs',"console.log('42')");
  assert.notEqual(await checkerVersion(root,command),editedHelper);
  assert.equal(await checkerVersion(root,{command:'npm test'}),null);
  const run={command:'cd check && node oracle.cjs'},opts={delivery:['check/oracle.cjs']};
  const policy=await checkerVersion(root,run,opts);
  await write('oracle.cjs','exports.answer=42;');
  assert.equal(await checkerVersion(root,run,opts),policy);
});

test('a Critic command can read the real absolute output but cannot overwrite it',async t=>{
  const root=await fixture(t),result=path.join(root,'result.txt');
  const code="const fs=require('fs'),p="+JSON.stringify(result)+"; console.log(fs.readFileSync(p,'utf8')); fs.writeFileSync(p,'17');";
  await writeFile(result,'42');await writeFile(path.join(root,'probe.cjs'),code);
  const planned=await prepareReviewCheck(root,{command:'node probe.cjs'});
  assert.ok(planned.args);
  if(planned.cleanup)t.after(planned.cleanup);
  const bash=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
  await assert.rejects(promisify(execFile)(bash,['--noprofile','--norc','-c',planned.args.command],{cwd:root}),error=>{
    assert.equal(error.stdout.trim(),'42');
    assert.ok(reviewGuardError(planned,{exitCode:error.code,stderr:error.stderr}));
    return true;
  });
  assert.equal(await readFile(result,'utf8'),'42');
});

test('Linux checker temp is writable and disposable while the public workspace stays protected',
  {skip:process.platform!=='linux'},async t=>{
    const root=await fixture(t);
    await writeFile(path.join(root,'probe.py'),[
      'import os, pathlib, tempfile',
      'p=pathlib.Path(tempfile.gettempdir(), "scratch.txt")',
      'p.write_text("scratch")',
      'print(p.read_text())',
      'print(p.parent)'
    ].join('\n'));
    const planned=await prepareReviewCheck(root,{command:'python3 probe.py'});
    assert.ok(planned.args && planned.cleanup,'a Linux read-only backend with private temp is required');
    t.after(planned.cleanup);
    const {stdout}=await promisify(execFile)('/bin/bash',['-c',planned.args.command],{cwd:root});
    const [actual,scratch]=stdout.trim().split('\n');
    assert.equal(actual,'scratch');
    assert.ok(path.basename(scratch).startsWith('hld-critic-'));
    await planned.cleanup();
    await assert.rejects(realpath(scratch),{code:'ENOENT'});
});

test('a review cannot request background execution or a wider file policy',async t=>{
  const root=await fixture(t);
  for(const bad of [{run_in_background:true},{sandbox_permissions:'danger-full-access'}]) {
    const plan=await prepareReviewCheck(root,{command:'node probe.cjs',...bad});
    assert.ok(plan.unavailable);assert.equal(plan.args,undefined);
  }
});
