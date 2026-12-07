import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {commandTargets,dependencyState,fingerprint,rangeReadTarget} from '../src/workspace.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';

function observation(stdout) {
  return {executed:true,complete:true,exitCode:0,stdout,stderr:''};
}
test('a literal sed range reuses one verified receipt, with a fresh read after an edit or explicit repeat',async t=>{
  const root=await mkdtemp(path.join(tmpdir(),'hld-range-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const task=new FullTask({workspace:root}),policy=new Policy(),file=path.join(root,'interp.py');
  await writeFile(file,'old\n');
  const args={command:'cd . && sed -n 1,84p interp.py'},targets=await commandTargets(root,args);
  assert.deepEqual(targets,['interp.py']);
  const deps=await dependencyState(root,targets),scope=await fingerprint(root);
  const call={name:'bash',callId:'read-1',arguments:args,commandDependencies:deps};
  task.observe(call,observation('old\n'),scope,scope,deps,deps,policy,'original');
  const feedback=task.before({...call,callId:'read-2'},policy,scope,deps);
  assert.equal(feedback.executed,false);
  assert.equal(feedback.evidence_id,'E1');
  assert.equal(feedback.excerpt,'old\n');
  assert.ok(task.before({...call,callId:'read-3'},policy,scope,deps).allowed);
  await writeFile(file,'new\n');
  assert.ok(task.before({...call,callId:'read-4'},policy,await fingerprint(root),await dependencyState(root,targets)).allowed);
});

test('range reuse excludes writes, external paths, runtime probes, and compound commands',()=>{
  for(const command of ['sed -i s/x/y/ interp.py','sed -n 1,84p /tmp/in.txt','cd outside && sed -n 1,84p interp.py',
    'sed -n 1,84p ../input.py','sed -n 1,84p interp.py && echo done','printf data | python3 interp.py','sed -n 1,84p -']) {
    assert.equal(rangeReadTarget('/app',{command}),null,command);
  }
  assert.equal(rangeReadTarget('/app',{command:'cd /app && sed -n 140,300p interp.py'}),'interp.py');
  assert.equal(rangeReadTarget('/app',{command:'sed -n 1,84p interp.py',run_in_background:true}),null);
});

test('interleaved identical diagnostics emit a bounded Solver hint and continue native execution',()=>{
  const task=new FullTask({workspace:'/app'}),policy=new Policy();
  const args={command:"printf 'example' | python3 interpreter.py"};
  let serial=0;
  function run(arguments_,stdout,scope='sha256:v1') {
    const call={name:'bash',callId:'probe-'+(++serial),arguments:arguments_};
    assert.ok(task.before(call,policy,scope,{}).allowed);
    return task.observe(call,observation(stdout),scope,scope,{}, {},policy,'native').row;
  }
  run(args,'15');run({command:'printf other'},'other');
  const repeated=run(args,'15');
  assert.equal(repeated.repeatedObservationOf,'E1');
  assert.deepEqual(task.panel(policy).result.repeated_diagnostic.receipts,['E1','E3']);
  run(args,'15');
  assert.equal(task.panel(policy).result.repeated_diagnostic,undefined);
  for(let i=4;i<=8;i++)run(args,'15');
  assert.equal(task.panel(policy).result.repeated_diagnostic.count,8);
  assert.equal(run(args,'16').repeatedObservationOf,undefined);
  assert.equal(run(args,'16','sha256:v2').repeatedObservationOf,undefined);
  assert.equal(run(args,'16','unknown:partial').repeatedObservationOf,undefined);
  assert.equal(run(args,'16','unknown:partial').repeatedObservationOf,undefined);
});
