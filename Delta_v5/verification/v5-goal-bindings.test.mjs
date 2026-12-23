import assert from 'node:assert/strict';
import test from 'node:test';
import {Subgoals} from '../src/subgoals.mjs';
import {actionKey} from '../src/policy.mjs';
import {verificationReceipt} from '../src/verification-receipt.mjs';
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
test('V5 matching uses the host cwd only, leaving stale, unrelated and unsafe checks unbound',()=>{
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
test('V5 dynamic binding uses actual execution, preserves goal semantics, advances and invalidates',()=>{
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
test('V5 stale changes, masked stages, echo and superseded evidence cannot install a checker',()=>{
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
test('V5 newly discovered targets need before and after fingerprints, silent checks must be substantive',()=>{
  const g=make(undefined,[]),empty={...claim,targets:['a.py'],exit_code:0,stdout_contains:[]};
  assert.throws(()=>g.bindObserved(empty,{E4:row(args,{dependenciesBefore:{}})},deps));
  assert.throws(()=>g.bindObserved(empty,{E4:row({command:'python puzzle.py'})},deps));
  assert.equal(g.bindObserved(empty,{E4:row(args,{stdout:''})},deps).passed,true);
});
function guarded(command='python check_a.py'){
  const quote='parse the requested syntax',c={arguments:{command},stdout_contains:['7 passed'],goal_ids:['G1'],
    requirement_quotes:[quote],provenance:{kind:'public_spec',author:'fixture',expected_rule:quote,
      sources:[{kind:'task',quote}],independence:'compares expected parse tree to the public rule'}};
  const a={command:'bwrap --ro-bind / / -- '+command,workdir:'/work'};
  const r=row(a,{callId:'kz-critic-check-23'});
  const receipt=verificationReceipt(c,r,r,null,{executedArguments:a,publicTask:quote});
  return [c,{...receipt,review_guard:'bwrap',check_available:true},r];
}
test('V5 an isolated check has a real host mapping to the public declaration and the current goal',()=>{
  const g=make(),[c,receipt,r]=guarded();
  for(const invalid of [{check_available:false},{review_guard:'unavailable'},{evidence_id:'E3'},{basis:{traceable:false}},
    {execution_identity:{...receipt.execution_identity,call_id:'other'}},{command:{command:'true'}}])
    assert.throws(()=>g.bindReviewed('G1',1,c,{...receipt,...invalid},r,deps));
  assert.throws(()=>g.bindReviewed('G1',1,{...c,goal_ids:['G2']},receipt,r,deps));
  assert.equal(g.bindReviewed('G1',1,c,receipt,r,deps).passed,true);
  assert.equal(g.state.items.G1.proof.via,'critic');assert.equal(g.state.active,'G2');
  g.observe(row(c.arguments,{id:'E5',exitCode:1,clean:false}));
  assert.equal(g.state.items.G1.status,'needs_recheck');
  assert.equal(g.state.active,'G1');
});
test('V5 only an explicitly guarded, current AppWorld read-back can establish an external-state goal',()=>{
  const g=make(undefined,[]),world={revision:2,submitted:false};
  const [c,receipt,r]=guarded('python /opt/experiment/client.py --read-only --file /app/check.py');
  assert.throws(()=>g.bindReviewed('G1',1,c,receipt,r,{}));
  g.syncWorld(world);
  assert.throws(()=>g.bindReviewed('G1',1,...guarded(),{},world));
  assert.throws(()=>g.bindReviewed('G1',1,c,receipt,r,{},{...world,revision:3}));
  assert.equal(g.bindReviewed('G1',1,c,receipt,r,{},world).passed,true);
  g.syncWorld(world);g.sync({});
  assert.equal(g.state.active,'G2');
  g.syncWorld({...world,revision:3});
  assert.equal(g.state.active,'G1');assert.equal(g.state.items.G1.proof,null);
});
