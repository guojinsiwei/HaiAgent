import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,rm,mkdir,symlink,readFile} from 'node:fs/promises';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {publicBrief,deliveryFocus,briefPaths,proposedGoals,reviewGoals,repairFocus,rememberPublicTests,changedChecks} from '../src/working-goals.mjs';
import {Subgoals} from '../src/subgoals.mjs';
import {progressView} from '../src/progress.mjs';
import {dependencyState} from '../src/workspace.mjs';
import {actionKey} from '../src/policy.mjs';

async function scratch(t){
  const root=await mkdtemp(path.join(tmpdir(),'dv4-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  return root;
}
test('handout references in the five archived LongCLI prompts stay scoped and refresh from observations',async t=>{
  const root=await scratch(t);
  const cases=(await readFile(new URL('replay-steps.jsonl',import.meta.url),'utf8')).trim().split('\n').map(s=>JSON.parse(s).doc).filter(doc=>doc?.task);
  assert.equal(cases.length,5);
  const expected={ap1400_2_hw:[],util:['time.txt'],cow:['time.txt'],thread:['answers-thread.txt','time.txt'],pgtbl:['time.txt','answers-pgtbl.txt']};
  for(const {task,requirements} of cases){
    const dir=task.match(/folder (\w+)/)[1];
    const questions=dir==='pgtbl'?['Which other xv6 system call(s) could be made faster using this shared page? Explain how.','For every leaf page in the vmprint output, explain what it logically contains and what its permission bits are.']:[];
    await writeFile(path.join(root,'INSTRUCTION.md'),['# Project',...questions,...requirements].join('\n'));
    const s={taskGoal:task,publicBrief:await publicBrief(root,task),startedAt:1200,usage:{requests:1,tools:2}};
    assert.deepEqual(briefPaths(s),expected[dir].map(name=>dir+'/'+name));
    if(!expected[dir].length)continue;
    await mkdir(path.join(root,dir));
    const refresh=async()=>progressView(s,{},await dependencyState(root,briefPaths(s)),root);
    await refresh();
    assert.deepEqual(s.delivery.missing,briefPaths(s));
    assert.equal(deliveryFocus(s,9201).session_elapsed_seconds,8);
    if(dir==='pgtbl')assert.deepEqual(deliveryFocus(s).items[1].questions,questions);
    for(const file of briefPaths(s))await writeFile(path.join(root,file),'1');
    await refresh();
    assert.equal(deliveryFocus(s),null);
  }
});
test('no implicit, nested, hidden or symlinked instruction reads, and no optional artifacts',async t=>{
  const root=await scratch(t);
  await writeFile(path.join(root,'README.md'),'Optional: write extra.txt\nRead the spec at inner.md.\nIf this lab had questions, write answers-*.txt.\nWrite result.txt from input.json.');
  await writeFile(path.join(root,'inner.md'),'Create private.txt');
  assert.equal(await publicBrief(root,'Develop this project.'),null);
  assert.equal(await publicBrief(root,'Read notes at ../outside.md'),null);
  await assert.rejects(publicBrief(root,'Read notes at verifier/README.md'),{code:'TASK_INSTRUCTION_INVALID_PATH'});
  assert.deepEqual((await publicBrief(root,'Read notes at "README.md" in folder demo.')).files.map(f=>f.path),['demo/result.txt']);
  await symlink(root,path.join(root,'linked'),'junction');
  await assert.rejects(publicBrief(root,'Consult notes at linked/README.md'),{code:'TASK_INSTRUCTION_UNSAFE_LINK'});
});
test('a working goal requires a matching clean observation and becomes stale after edits',()=>{
  const g=new Subgoals(),args={command:'pytest -q',description:'check return value'};
  const v={title:'Check',acceptance:'public behavior',targets:['lib.py'],status:'check_passed',verification:{arguments:args,stdout_contains:['passed']}};
  const plan=proposedGoals([v,{...v,verification:{arguments:{command:'echo passed'},stdout_contains:['passed']}}]);
  g.admit({subgoal_plan:plan});
  assert.equal(reviewGoals(g)[0].status,'pending');
  assert.equal(reviewGoals(g)[1].public_check,undefined);
  const d={'lib.py':'file:a'};
  const obs={id:'E1',key:actionKey({name:'bash',arguments:args}),arguments:args,executed:true,complete:true,clean:true,exitCode:0,stdout:'failed',dependenciesBefore:d,dependenciesAfter:d};
  assert.equal(g.observe(obs)[0].passed,false);
  assert.equal(repairFocus('repair_implementation',{}, {open:()=>[]},g,null).goal.id,'G1');
  assert.equal(g.observe({...obs,id:'E2',stdout:'1 passed'})[0].passed,true);
  assert.equal(reviewGoals(g)[0].current_receipt,'E2');
  g.sync({'lib.py':'file:b'});
  assert.equal(reviewGoals(g)[0].current_receipt,null);
  assert.equal(reviewGoals(g)[0].status,'needs_recheck');
});
test('changing a mock or dropping a duplicate assertion triggers a focused warning, adding tests or restoring does not',async t=>{
  const root=await scratch(t),s={},name='test_public.py',p=path.join(root,name);
  const original="monkeypatch.setattr(lib, 'version', old)\nassert ok\nassert ok\n";
  await writeFile(p,original);
  await rememberPublicTests(s,root,[name,'library.py']);
  assert.ok(!JSON.stringify(s).includes('monkeypatch'));
  await writeFile(p,original+'assert extra\n');
  assert.deepEqual(await changedChecks(s,root),[]);
  await writeFile(p,"monkeypatch.setattr(lib, 'version', new)\nassert ok\n");
  await rememberPublicTests(s,root,[name]);
  assert.deepEqual(await changedChecks(s,root),[{path:name,original_lines:[1,3],count:2}]);
  await writeFile(p,original);
  assert.deepEqual(await changedChecks(s,root),[]);
});
