import assert from 'node:assert/strict';
import test from 'node:test';
import {createHash} from 'node:crypto';
import {lstat, mkdir, mkdtemp, rm, symlink, unlink, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {dependencyState, fingerprint} from '../src/workspace.mjs';

const unknown='unknown:incomplete_workspace_observation';
const posix={skip:process.platform==='win32' && 'Run POSIX symlink tests on Linux or WSL'};
async function tree(t) {
  const tmp=await mkdtemp(path.join(tmpdir(),'delta-fingerprint-'));
  t.after(()=>rm(tmp,{recursive:true,force:true}));
  const root=path.join(tmp,'repo');
  await mkdir(root);
  for(const name of ['.git','aliases','symlink_module']) await mkdir(path.join(root,name));
  await writeFile(path.join(root,'.git','config'),'ignored');
  for(const name of ['__init__.py','symlink_module.py']) await writeFile(path.join(root,'symlink_module',name),'ok');
  return root;
}

test('ordinary trees retain the frozen hash, ordering, .git exclusion and bounds',async t=>{
  const root=await tree(t);
  const h=createHash('sha256');
  for(const parts of [['aliases'],['symlink_module'],['symlink_module','__init__.py'],['symlink_module','symlink_module.py']]){
    const name=path.join(...parts), stat=await lstat(path.join(root,name));
    h.update(name+'\0'+stat.mode+'\0');
    if(stat.isFile())h.update('ok\0');
  }
  assert.equal(await fingerprint(root),'sha256:'+h.digest('hex'));
  assert.equal(await fingerprint(root,{maxFiles:1}),unknown);
  assert.equal(await fingerprint(root,{maxBytes:3}),unknown);
});

test('two repository aliases can precede their regular targets; link spelling, destination and contents are bound',posix,async t=>{
  const root=await tree(t), first=path.join(root,'aliases','__init__.py');
  const one='../symlink_module/__init__.py', two='../symlink_module/symlink_module.py';
  await symlink(one,first);
  await symlink(two,path.join(root,'aliases','symlink_module.py'));
  const hash=await fingerprint(root);
  assert.match(hash,/^sha256:[0-9a-f]{64}$/);
  assert.equal(await fingerprint(root),hash);
  assert.equal(await fingerprint(root,{maxFiles:3}),unknown);
  assert.equal(await fingerprint(root,{maxBytes:4+one.length+two.length-1}),unknown);
  assert.equal((await dependencyState(root,['aliases/__init__.py']))['aliases/__init__.py'],'unknown');
  await writeFile(path.join(root,'symlink_module','__init__.py'),'changed');
  assert.notEqual(await fingerprint(root),hash);
  await writeFile(path.join(root,'symlink_module','__init__.py'),'ok');
  assert.equal(await fingerprint(root),hash);
  await unlink(first);
  await symlink(two,first);
  const retargeted=await fingerprint(root);
  assert.match(retargeted,/^sha256:/);
  assert.notEqual(retargeted,hash);
});

test('dangling, external, directory, ambiguous and hidden intermediary targets stay unknown',posix,async t=>{
  const root=await tree(t), entry=path.join(root,'link');
  await writeFile(path.join(root,'..','outside'),'outside');
  for (const raw of ['../outside','../repo/symlink_module/__init__.py',path.join(root,'symlink_module','__init__.py'),
                     '.git/config','.git/../symlink_module/__init__.py','absent/../symlink_module/__init__.py',
                     'symlink_module','symlink_module/__init__.py/','symlink_module/nonexistent',
                     'symlink_module/__init__.py/../__init__.py','symlink_module//__init__.py',
                     'link','link/../symlink_module/__init__.py','C:/file','..\\outside',Buffer.from([255])]){
    await symlink(raw,entry);
    assert.equal(await fingerprint(root),unknown,String(raw));
    await unlink(entry);
  }
});

test('neither a chain nor a cycle can impersonate observed files',posix,async t=>{
  const root=await tree(t), a=path.join(root,'a'), b=path.join(root,'b');
  await symlink('symlink_module/__init__.py',b);
  await symlink('b',a);
  assert.equal(await fingerprint(root),unknown);
  await unlink(b);
  await symlink('a',b);
  assert.equal(await fingerprint(root),unknown);
});
