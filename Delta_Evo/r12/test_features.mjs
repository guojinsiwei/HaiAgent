import test from 'node:test';
import assert from 'node:assert/strict';
import {FEATURE_NAMES, describe} from './features.mjs';

const route={id:'D1',hypothesis:'The filter may target the wrong owner',
  target:'filter owner',progress_signal:'The tests pass'};
const row=(args={})=>({id:'E1',semanticRoute:'D1',executed:true,complete:true,
  key:'one',exitCode:0,tool:'read',stdout:'read something',before:'sha256:A',after:'sha256:A',...args});
const vec=(rows,opts={})=>describe({goal:'Fix the filter',route,rows,...opts}).features;

test('installation guidance cannot change the task objective',()=>{
  const goal='What is the oldest document across all my accounts?';
  const plain=vec([],{goal});
  const guide='\n\nSimulated AppWorld time 2023-05-18T12:00:00\nCheck after changing. Verify all updates.';
  assert.deepEqual(plain,vec([],{goal:goal+guide}));
  assert.equal(plain.goal_inspect+plain.goal_scope+plain.goal_order,3);
  assert.equal(plain.goal_change+plain.goal_verify,0);
});

test('fixed representation and explicit missing conditions',()=>{
  const {text,features}=describe();
  assert.deepEqual(Object.keys(features),FEATURE_NAMES);
  assert.equal(FEATURE_NAMES.length,new Set(FEATURE_NAMES).size);
  assert.ok(Object.values(features).every(x=>x===0||x===1));
  assert.equal(text,'goal unknown | hypothesis unknown | expect unknown | observed incomplete');
});

test('case metadata, final score and terminal text are never model inputs or part of a descriptor',()=>{
  const x=row({stdout:'answer_private_756',id:'E2'});
  const clean=describe({rows:[x],route});
  assert.deepEqual(describe({rows:[{...x,taskSuccess:true,oracle:1}],route,task:'secret',score:1}),clean);
  assert.doesNotMatch(clean.text,/answer_private|filter|owner|secret/);
  assert.equal(clean.features.progress_local_only,1);
  assert.equal(clean.features.hypothesis_uncertain,1);
});

test('route-local solver evidence excludes control events, background, reviewer and other routes',()=>{
  const x=row({checkStatus:'public_check_passed'});
  const ignored=[{jobStage:'launch'},{jobStage:'final'},{semanticRoute:'D2'},
      {callId:'kz-critic-1'},{callId:'kz-rollback-1'},{executed:false}];
  assert.deepEqual(vec([x,...ignored.map(row)]),vec([x]));
  assert.deepEqual(vec([x,...Array.from({length:7},()=>row())]),vec(Array.from({length:7},()=>row())));
});

test('incomplete data and suspect results provide no support',()=>{
  for (const p of [{complete:false},{timedOut:true},{aborted:true},{nativeToolError:true}]) {
    const f=vec([row({...p,checkStatus:'public_check_passed',exitCode:1})]);
    assert.equal(f.observed_incomplete,1);
    assert.equal(f.observed_failed+f.progress_checked+f.expect_mismatch+f.expect_match,0);
  }
  assert.equal(vec([row({suspect:true,checkStatus:'public_check_passed'})]).progress_checked,0);
});

test('new route-related evidence differs from repeated and merely changing observations',()=>{
  const initial=row();
  const repeat=vec([initial,row({id:'E2'})]);
  assert.equal(repeat.observed_repeat,1);
  assert.equal(repeat.progress_stalled,1);
  const relevant=vec([initial,row({id:'E2',stdout:'owner information'})]);
  assert.equal(relevant.observed_repeat,0);
  assert.equal(relevant.observed_novel,1);
  assert.equal(relevant.progress_new_info,1);
  const cosmetic=vec([initial,row({id:'E2',stdout:'unrelated timestamp'})]);
  assert.equal(cosmetic.observed_novel,1);
  assert.equal(cosmetic.progress_new_info,0);
});

test('empty search is distinct from command failure and repeated empty searches can stall',()=>{
  const x=row({tool:'grep',exitCode:1,stdout:'No matches'});
  assert.equal(vec([x]).observed_miss,1);
  assert.equal(vec([x]).observed_failed,0);
  assert.equal(vec([x,row({...x,key:'two'})]).progress_stalled,1);
});

test('a verified local test can confirm or contradict an expectation, but keywords cannot',()=>{
  const opts={tool:'bash',category:'test',stdout:'4 passed'};
  const clean=vec([row(opts)]);
  assert.equal(clean.observed_check,1);
  assert.equal(clean.expect_match,0);
  assert.equal(clean.progress_checked,0);
  const pass=vec([row({...opts,checkStatus:'public_check_passed'})]);
  assert.equal(pass.hypothesis_consistent,1);
  assert.equal(pass.expect_match,1);
  for(const p of [{category:'test',stdout:'2 failed',exitCode:1},{checkStatus:'public_check_failed'}]) {
    const fail=vec([row({...opts,...p})]);
    assert.equal(fail.expect_mismatch,1);
    assert.equal(fail.hypothesis_challenged,1);
  }
  for(const p of [{category:'generic',stdout:'2 failed',exitCode:1},{stdout:'2 failed'}, {stdout:'missing',exitCode:1}])
    assert.equal(vec([row({...opts,...p})]).expect_mismatch,0);
  assert.equal(vec([row({...opts,checkStatus:'public_check_passed'})],{route:{progress_signal:'tests should not pass'}}).expect_match,0);
});

test('previous failed attempts retain the distinction between stable and changing symptoms',()=>{
  const a=row({tool:'bash',stderr:'X',exitCode:1,stdout:''});
  assert.equal(vec([a,a]).progress_repeated_failure,1);
  assert.equal(vec([a,{...a,stderr:'Y'}]).progress_changed_failure,1);
  assert.equal(vec([a,{...a,key:'different',stderr:'Y'}]).progress_changed_failure,0);
  assert.equal(vec([{...a,stderr:'permission denied'}]).hypothesis_blocked,1);
});

test('a changed workspace stays unverified until a public check and never confirms an external update',()=>{
  const edit=row({tool:'edit',after:'sha256:B'});
  const read=row({before:'sha256:B',after:'sha256:B'});
  assert.equal(vec([edit,read]).progress_unchecked,1);
  assert.equal(vec([edit,{...read,checkStatus:'public_check_passed'},read]).progress_unchecked,0);
  const f=vec([edit],{goal:'修改内容后验证',route:{progress_signal:'update the record'},memory:[{}],rival:true});
  for(const n of ['observed_changed','expect_change','goal_change','goal_verify','memory','rival']) assert.equal(f[n],1);
  assert.equal(f.expect_match,0);
});

test('matching abstract states generate the same vector across unrelated domains',()=>{
  function context(noun) {
    return describe({goal:'Locate and change '+noun,route:{hypothesis:'Maybe the '+noun+' is stale',
      target:noun,progress_signal:'Verify changes'},rows:[row({stdout:'data'}),
      row({key:noun,stdout:'Look at '+noun})]});
  }
  assert.deepEqual(context('customer'),context('component'));
});
