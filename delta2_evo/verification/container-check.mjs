import {prepareReviewCheck} from '../src/review-workspace.mjs';
import {worldControl} from '../src/appworld-review.mjs';
import {spawnSync} from 'node:child_process';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const root=process.cwd();
const run=async command=>{
  const q=await prepareReviewCheck(root,{command});
  assert.equal(q.mode,'isolated');
  const p=spawnSync('/bin/bash',['-c',q.args.command],{encoding:'utf8',timeout:145000});
  if (p.error) throw p.error;
  if(p.status===125)throw Error(p.stderr);
  return p;
};
const prior=await worldControl();
try{
  if(prior)await worldControl(true);
  const denied=await run("python -c 'open(\"forbidden.txt\",\"w\").write(\"x\")'");
  assert.match(denied.stderr,/Read-only file system/);
  assert(!fs.existsSync('forbidden.txt'));
  const bad=await run("python -c 'assert 0 == 1, \"boundary mismatch\"'");
  assert.equal(bad.status,1);
  assert.match(bad.stderr,/AssertionError: boundary mismatch/);
  const good=await run(prior?'python /opt/experiment/client.py --read-only --file /app/probe.py':
    'python -m pytest -q test_probe.py');
  assert.equal(good.status,0,good.stderr+good.stdout);
  assert.match(good.stdout,prior?/api-check-ok/:/1 passed/);
  assert.equal(fs.readFileSync(root+'/EVO_TASK.md','utf8').length>0,true);
  console.log(JSON.stringify({read_only:true,counterexample:true,publicCheck:true}));
} finally {
  if(prior)await worldControl(prior.read_only??false);
}
