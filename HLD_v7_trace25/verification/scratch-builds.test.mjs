import assert from 'node:assert/strict';
import test from 'node:test';
import {observeDiagnostics,scratchFollowup} from '../src/diagnostic-feedback.mjs';

function setup() {
  const task={state:{observed:0},planner:{queue(){throw Error('an advisory queued a role');}}};
  return ({n,root='/tmp/work',input='samples.txt',body='int main(){return 0;}',scope='sha256:workspace',stream='sample',complete=true})=>{
    const id=++task.state.observed;
    const command=`cd ${root} && cat > probe${n}.c <<'EOF'\n${body}\nEOF\ncc -O2 -o probe${n} probe${n}.c && ./probe${n} ${input}`;
    const call={name:'bash',arguments:{command},callId:'call-'+id};
    assert.equal(scratchFollowup(task,call,scope),null);
    const row={complete,executed:true,exitCode:0,id:'E'+id,before:scope,after:scope,rawHashes:{stdout:stream,stderr:'empty'}};
    observeDiagnostics(task,call,row);
    return row.repeatedScratchBuild;
  };
}

test('numbered builds keep native execution and compare actual streams',()=>{
  const run=setup();
  run({n:1});run({n:2});
  assert.deepEqual(run({n:3}),{receipts:['E1','E2','E3'],matching_streams:true});
  assert.equal(run({n:4}),undefined);
  const dynamic=setup(), scope='unknown:dynamic_command_state';
  dynamic({n:1,scope,stream:'one'});dynamic({n:2,scope,stream:'two'});
  assert.equal(dynamic({n:3,scope,stream:'three'}).matching_streams,false);
});

test('changes of source, arguments or known workspace prevent grouping',()=>{
  for(const variation of [{body:'int main(){return 1;}'},{input:'baseline.txt'},{scope:'sha256:changed'},
                           {complete:false},{n:2},{root:'/app'},{root:'/tmp/../app'}]){
    const run=setup();run({n:1});run({n:2});
    assert.equal(run({n:3,...variation}),undefined);
  }
});
