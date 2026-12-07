// Offline release checks. Test adapters and example driver make zero network calls.
import {spawnSync} from 'node:child_process';
import {readdir,readFile,writeFile,mkdir,mkdtemp,rm} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {createHash} from 'node:crypto';
const root=resolve(import.meta.dirname,'..');
const output=join(root,'verification');await mkdir(output,{recursive:true});
const run=args=>{
  const r=spawnSync(process.execPath,args,{cwd:root,encoding:'utf8',maxBuffer:4*1024*1024,windowsHide:true});
  if(r.error)throw r.error;return r;
};
const tests=(await readdir(join(root,'tests'))).filter(n=>n.endsWith('.test.mjs')).sort().map(n=>'tests/'+n);
const tested=run(['--test','--test-reporter=tap',...tests]);
await writeFile(join(output,'tests.tap'),tested.stdout+tested.stderr);
if(tested.status!==0)throw new Error('Offline tests failed; see verification/tests.tap');
const check=run(['src/cli.mjs','check']);if(check.status!==0)throw new Error(check.stderr);
if(JSON.parse(check.stdout).version!==JSON.parse(await readFile(join(root,'package.json'),'utf8')).version)throw new Error('CLI release identity mismatch');
const dir=await mkdtemp(join(tmpdir(),'t-hld-verify-'));
let demo;
try{
  const r=run(['src/cli.mjs','campaign','--driver','examples/offline-learning.mjs','--out',dir]);
  if(r.status!==0)throw new Error(r.stderr);
  demo=JSON.parse(r.stdout);
  if(demo.publication.synthetic!==true||demo.results.length!==1)throw new Error('Offline publication contract failed');
}finally{
  if(!resolve(dir).startsWith(resolve(join(tmpdir(),'t-hld-verify-'))))throw new Error('Unexpected temporary path');
  await rm(dir,{recursive:true,force:true});
}
const files=['package.json','package-lock.json',...(await readdir(join(root,'src'))).filter(n=>n.endsWith('.mjs')).map(n=>'src/'+n),...tests];
const sourceHashes=Object.fromEntries(await Promise.all(files.map(async path=>[path,createHash('sha256').update(await readFile(join(root,path))).digest('hex')])));
const report={version:JSON.parse(await readFile(join(root,'package.json'),'utf8')).version,checkedAt:new Date().toISOString(),platform:process.platform,node:process.version,
  scope:'Offline fixtures, native DSH loop, real local platform shell, synthetic learning CLI. No paid model or benchmark run.',
  tests:Number(tested.stdout.match(/^# tests (\d+)/m)?.[1]),passed:Number(tested.stdout.match(/^# pass (\d+)/m)?.[1]),
  failed:Number(tested.stdout.match(/^# fail (\d+)/m)?.[1]),check:JSON.parse(check.stdout),
  syntheticCampaign:{policyId:demo.publication.policyId,synthetic:demo.publication.synthetic,heldOutRuns:demo.results.length},sourceHashes};
await writeFile(join(output,'offline.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({...report,sourceHashes:undefined},null,2));
