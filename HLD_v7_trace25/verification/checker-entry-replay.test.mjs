import assert from 'node:assert/strict';
import {mkdtemp, readFile, realpath, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {checkerUnavailable} from '../src/submission-review.mjs';
import {missingTemporaryChecker} from '../src/review-workspace.mjs';

const plans=JSON.parse(await readFile(new URL('positive-checkers.json',import.meta.url)));
const observed=receipt=>({...receipt, observation_complete:true,
  execution_identity:{exact_command:true}, command_execution:'failed'});

test('three archived plans identify missing scripts before registering new gaps', async t=>{
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hld-replay-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const slash=name=>name.replaceAll('\\','/');
  let count=0;
  for(const run of plans.filter(run=>run.task!=='prove-plus-comm')) {
    const actual=observed(run.missing_receipt);
    assert.equal(checkerUnavailable(actual,'', '/app'),true);
    assert.equal(checkerUnavailable({...actual,stderr:'AssertionError: result differs'},'', '/app'),false);
    for(const check of run.plan.checks) {
      // Remap only the archived /app and /tmp locations to the offline fixture.
      const filename=path.basename(check.arguments.command.split(' ').at(-1));
      const args={command:check.arguments.command.replace('cd /app','cd "'+slash(root)+'"')
        .replace('/tmp/'+filename,filename)};
      const issue={newObligation:run.plan.new_gaps.length>0};
      assert.equal(await missingTemporaryChecker(root,args,'Deliver the result.',issue),true);
      assert.equal(await missingTemporaryChecker(root,args,'Create '+filename,issue),false);
      await writeFile(path.join(root,filename),'');
      assert.equal(await missingTemporaryChecker(root,args,'Deliver the result.',issue),false);
      count++;
    }
  }
  assert.equal(count,6);
});

test('missing interpreter entry, missing input and delivery failures remain distinct',()=>{
  const receipt=observed({command:{command:'bash /workspace/check_gap1.sh'},
    stderr:'bash: /workspace/check_gap1.sh: No such file or directory\n'});
  assert.equal(checkerUnavailable(receipt,'Compile a proof.','/workspace'),true);
  assert.equal(checkerUnavailable(receipt,'Create check_gap1.sh.','/workspace'),false);
  assert.equal(checkerUnavailable({...receipt,stderr:'bash: /workspace/input.sh: No such file or directory'},'','/workspace'),false);
  assert.equal(checkerUnavailable({...receipt,command:{command:'bash -c "echo x"'}},'','/workspace'),false);
});
