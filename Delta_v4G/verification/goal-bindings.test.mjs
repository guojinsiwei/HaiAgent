import assert from 'node:assert/strict';
import test from 'node:test';
import {Subgoals} from '../src/subgoals.mjs';
import {actionKey} from '../src/policy.mjs';
import {SubgoalController} from '../src/subgoal-controller.mjs';
import {verificationMatches,verificationKey} from '../src/verification-identity.mjs';

const deps={'a.py':'file:base','b.py':'file:next'};
const args={command:'python -m pytest -q test_a.py',workdir:'/work',timeoutMs:20000};
const check={arguments:{command:args.command},stdout_contains:['7 passed']};
function make(verification,targets=['a.py']) {
  const g=new Subgoals();
  g.workspace='/work';
  g.admit({subgoal_plan:[
    {id:'G1',title:'Parse',acceptance:'parse the requested syntax',targets,depends_on:[],verification},
    {id:'G2',title:'Emit',acceptance:'emit the requested format',targets:['b.py'],depends_on:['G1']}
  ]});
  return g;
}
function row(a=args,patch={}) {
  return {id:'E4',tool:'bash',callId:'native-1',command:a.command,arguments:a,key:actionKey({name:'bash',arguments:a}),
    executed:true,complete:true,clean:true,suspect:false,exitCode:0,stdout:'7 passed',category:'test',
    dependenciesBefore:deps,dependenciesAfter:deps,before:'sha256:t',after:'sha256:t',...patch};
}
const claim={subgoal_id:'G1',revision:1,evidence_id:'E4',reason:'The focused test verifies parser behavior.',stdout_contains:['7 passed']};
test('V4G matching uses the host cwd only, leaving stale, unrelated and unsafe checks unbound',()=>{
  const g=make(check);
  assert.notEqual(verificationKey(check.arguments),verificationKey(args));
  for(const a of [{...args,workdir:'/work/sub'},{...args,workdir:'/work/sub/..'},{...args,command:args.command+' -k xyz'},
    {...args,run_in_background:true},{...args,sandbox_permissions:'other'}])
    assert.deepEqual(g.observe(row(a)),[]);
  assert.equal(verificationMatches(check.arguments,row()),false);
  assert.equal(g.observe(row())[0].passed,true);
  assert.equal(g.state.active,'G2');
  assert.equal(g.observe(row({...args,timeoutMs:2000},{id:'E5',complete:false,exitCode:null}))[0].passed,false);
  assert.equal(g.state.active,'G1');
  assert.equal(g.state.items.G1.proof,null);
});
test('V4G dynamic binding uses actual execution, preserves goal semantics, advances and invalidates',()=>{
  const g=make(), e={E4:row()};
  const hint=new SubgoalController().tick(g,{evidence:e,dependencies:deps});
  assert.match(hint.notice,/goal_bindings/);
  assert.deepEqual(hint.view.verification_candidates[0].eligible_goals,['G1']);
  assert.equal(g.state.items.G1.status,'pending');
  const result=g.bindObserved(claim,e,deps);
  assert.equal(result.passed,true);assert.equal(result.revision,2);
  assert.equal(g.state.items.G1.definition.acceptance,'parse the requested syntax');
  assert.equal(g.state.items.G1.definition.verification.arguments.command,args.command);
  assert.equal(g.state.items.G1.lastEvidence,'E4');assert.equal(g.state.active,'G2');
  assert.throws(()=>g.bindObserved(claim,e,deps),/stale/);
  assert.equal(g.bindObserved({...claim,revision:2},e,deps).duplicate,true);
  g.sync({...deps,'a.py':'file:changed'});
  assert.equal(g.state.items.G1.status,'needs_recheck');
  assert.equal(g.state.active,'G1');
});
test('V4G stale changes, masked stages, echo and superseded evidence cannot install a checker',()=>{
  for(const e of [{E4:row(args,{dependenciesBefore:{}})},{E4:row(args,{clean:false})},
    {E4:row({command:'echo "7 passed"'})},{E4:row({command:'cat status.txt'})},
    {E4:row({command:'python -c "print(7)"'})},{E4:row(args,{key:'forged'})},
    {E4:row(),E5:row({...args,timeoutMs:30000},{id:'E5',exitCode:1,clean:false})}]){
    const g=make();
    assert.throws(()=>g.bindObserved({...claim,passed:true},e,deps));
    assert.equal(g.state.items.G1.revision,1);assert.equal(g.state.items.G1.proof,null);
    if(e.E5)assert.deepEqual(new SubgoalController().tick(g,{evidence:e,dependencies:deps}).view.verification_candidates,[]);
  }
});
test('V4G newly discovered targets need before and after fingerprints, silent checks must be substantive',()=>{
  const g=make(undefined,[]),empty={...claim,targets:['a.py'],exit_code:0,stdout_contains:[]};
  assert.throws(()=>g.bindObserved(empty,{E4:row(args,{dependenciesBefore:{}})},deps));
  assert.throws(()=>g.bindObserved(empty,{E4:row({command:'python puzzle.py'})},deps));
  assert.equal(g.bindObserved(empty,{E4:row(args,{stdout:''})},deps).passed,true);
});

import {readFileSync} from 'node:fs';
import {proposedGoals} from '../src/working-goals.mjs';
import {directCheck,versionOfWorld} from '../src/goal-evidence.mjs';
const excerpts=readFileSync(new URL('./v4-goal-excerpts.jsonl',import.meta.url),'utf8').trim().split('\n').map(s=>JSON.parse(s));
test('real xarray E20 updates the registered goal and invalidates after changes',()=>{
  const {goal,row,accepted}=excerpts.find(e=>e.name.includes('xarray'));
  assert.equal(accepted,true);
  const g=new Subgoals();g.workspace='/testbed';
  g.admit({subgoal_plan:[goal,...proposedGoals([goal,{title:'precedence',acceptance:'Choose the right source when they disagree',targets:goal.targets,depends_on:['G1']}]).slice(1)]});
  assert.equal(g.observe(row)[0].passed,true);
  assert.equal(g.state.active,'G2');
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

test('plain pytest display prefixes work but remain part of the actual check identity',()=>{
  const a={...args,command:'DISPLAY=:99 QT_QPA_PLATFORM=offscreen '+args.command};
  assert.equal(make().bindObserved(claim,{E4:row(a)},deps).passed,true);
  assert.equal(verificationMatches(a,row(args),'/work'),false);
  assert.equal(verificationMatches(a,row({...a,command:a.command.replace(':99',':100')}),'/work'),false);
  for(const command of ['DISPLAY=:99 echo ok','QT_QPA_PLATFORM=offscreen pytest -q && echo ok','DISPLAY=:99 cat x.py'])
    assert.equal(directCheck({command}),false);
});
test('AppWorld goal requires a native read-back at the current revision and expires when state changes',()=>{
  const old=process.env.KZ_APPWORLD;
  process.env.KZ_APPWORLD='1';
  try{
    const g=make(undefined,[]),w={revision:2,submitted:false};
    const a={command:'python /opt/experiment/client.py --read-only --file check.py'};
    g.syncWorld(w);
    assert.throws(()=>g.bindObserved(claim,{E4:row(a)},deps));
    const e={E4:row(a,{goalWorld:versionOfWorld(w)})};
    assert.equal(g.bindObserved(claim,e,deps).passed,true);
    g.syncWorld({...w,revision:3});
    assert.equal(g.state.items.G1.status,'needs_recheck');
    assert.throws(()=>g.bindObserved({...claim,revision:2},e,deps));
  }finally{if(old===undefined)delete process.env.KZ_APPWORLD;else process.env.KZ_APPWORLD=old;}
});
