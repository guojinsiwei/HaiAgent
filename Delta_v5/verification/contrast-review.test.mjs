import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {writeFile,mkdtempDisposable} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {Subgoals} from '../src/subgoals.mjs';
import {assessPlan,assessContrast,patchState,patchWarning,testAnchor} from '../src/contrast-review.mjs';
import {proposedGoals,repairFocus} from '../src/working-goals.mjs';

const excerpts=readFileSync(new URL('./v4-goal-excerpts.jsonl',import.meta.url),'utf8').trim().split('\n').map(s=>JSON.parse(s));
const receipt={passed:true,check_available:true,observation_complete:true,execution_identity:{exact_command:true},
  evidence_id:'E24',basis:{level:'attributed_correctness_basis'},stdout:'source=x'};
const observed={arguments:{command:'python regression.py'},contrast:{scenario:'different coordinate sources',expected:'source=x',alternative:'source=condition'}};

test('real xarray E20 updates only the registered test, while its old critic plan cannot resolve precedence',()=>{
  const {goal,row,description,accepted}=excerpts.find(e=>e.name.includes('xarray'));
  assert.equal(accepted,true);
  const g=new Subgoals();g.workspace='/testbed';
  g.admit({subgoal_plan:[goal,...proposedGoals([goal,{title:'precedence',acceptance:'Choose the right source when they disagree',targets:goal.targets,depends_on:['G1']}]).slice(1)]});
  assert.equal(g.observe(row)[0].passed,true);
  assert.equal(g.state.active,'G2');
  const plan=assessPlan([{arguments:{description,command:row.command}}],[receipt],[{}],true);
  assert.equal(plan.ok,false);
  assert.equal(plan.probes[0].status,'insufficient');
  g.sync({...row.dependenciesAfter,[goal.targets[0]]:'file:changed'});
  assert.equal(g.state.active,'G1');
});
test('real compressor E8 binds but a composite receipt with clean=false cannot pass',()=>{
  const {goal,row}=excerpts.find(e=>e.name.includes('compressor'));
  const g=new Subgoals();g.workspace='/app';
  g.admit({subgoal_plan:[goal]});
  assert.equal(g.observe(row)[0].passed,false);
  assert.equal(g.state.items.G1.lastEvidence,'E8');
  assert.equal(g.state.items.G1.status,'needs_work');
});
test('the actual result must separate the predictions, with a valid attributable receipt',()=>{
  const assess=(check=observed,r=receipt)=>assessContrast(check,r).status;
  assert.equal(assess(),'supported');
  assert.equal(assess(observed,{...receipt,stdout:'source=condition'}),'alternative');
  for(const stdout of ['source=x\nsource=condition','1 passed','source=xyz',''])assert.equal(assess(observed,{...receipt,stdout}),'insufficient');
  assert.equal(assess({...observed,arguments:{command:'echo source=x'}}),'insufficient');
  assert.equal(assess({...observed,contrast:{...observed.contrast,alternative:'source=x'}}),'insufficient');
  assert.equal(assess(observed,{...receipt,observation_complete:false}),'unavailable');
  assert.equal(assess(observed,{...receipt,check_available:false}),'unavailable');
  assert.equal(assessPlan([{}],[receipt],[],true).ok,false);
  assert.equal(assessPlan([{}],[receipt],[],false).ok,true);
});
test('a regression must select the named test with the same assertion on the same file',async()=>{
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'v5-test-'));
  const p=path.join(dir.path,'test_source.py');
  const c={arguments:{command:'python -m pytest -q test_source.py::test_winner'},contrast:{
    scenario:'distinguish source columns',test_file:'test_source.py',test_name:'test_winner',
    assertion:'assert chosen == wanted',expected:'wanted',alternative:'other'}};
  const r={...receipt,stdout:'1 passed in 0.1s'};
  await writeFile(p,'def test_winner():\n    pass\n\ndef test_ignored():\n    assert chosen == wanted\n');
  assert.equal(await testAnchor(dir.path,c),null);
  await writeFile(p,'def test_winner():\n    assert chosen == wanted\n');
  const before=await testAnchor(dir.path,c);
  assert.ok(before);
  assert.equal(await testAnchor(dir.path,{...c,arguments:{...c.arguments,workdir:'elsewhere'}}),null);
  assert.equal(assessContrast(c,r,before,before).status,'supported');
  assert.equal(assessContrast({...c,arguments:{command:'pytest test_source.py::test_ignored'}},r,before,before).status,'insufficient');
  await writeFile(p,'def test_winner():\n    assert True\n');
  assert.equal(assessContrast(c,r,before,await testAnchor(dir.path,c)).status,'insufficient');
});
test('the archived pylint zero-byte delivery triggers an implementation request, adding tests alone does not resolve it',async()=>{
  assert.equal(excerpts.find(e=>e.name.includes('pylint')).bytes,0);
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'v5-worktree-'));
  const git=(...args)=>execFileSync('git',args,{cwd:dir.path,windowsHide:true,stdio:'pipe'});
  git('init','-q');
  await writeFile(path.join(dir.path,'lib.py'),'def f(): return 0\n');
  git('add','lib.py');git('-c','user.name=Offline','-c','user.email=offline@example.org','-c','commit.gpgsign=false','commit','-qm','fixture');
  const before=await patchState(dir.path);
  assert.ok(patchWarning(before,await patchState(dir.path)));
  await writeFile(path.join(dir.path,'test_x.py'),'assert f() == 1\n');
  assert.ok(patchWarning(before,await patchState(dir.path)));
  await writeFile(path.join(dir.path,'lib.py'),'def f(): return 1\n');
  assert.equal(patchWarning(before,await patchState(dir.path)),null);
});
test('unavailable review uses the actual diagnostic, not the old inaccessible checker',()=>{
  const focus=repairFocus('checker_unavailable',[{command:{command:'python missing.py'},error:'no such file'}],
    {open:()=>[{id:'Gap-1',next_step:'rerun missing.py'}]},new Subgoals(),null);
  assert.equal(focus.next,'no such file');
  assert.match(focus.action,/Change the verification/);
});
