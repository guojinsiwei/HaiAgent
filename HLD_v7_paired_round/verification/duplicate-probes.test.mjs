import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {observeDiagnostics,repeatedReviewProbe,scratchFollowup} from '../src/diagnostic-feedback.mjs';

const scope='sha256:unchanged';
const call=command=>({name:'bash',arguments:{command},callId:'solver'});
function observed(action,n,overrides={}) {
  return {id:'E'+n,tool:action.name,callId:action.callId,arguments:action.arguments,executed:true,
    complete:true,exitCode:0,before:scope,after:scope,rawHashes:{stdout:'value'+n,stderr:'empty'},...overrides};
}
const probe=call('python3 measure.py');
const state=()=>({critic:{rounds:1},evidenceNext:7,evidence:Object.fromEntries(
  Array.from({length:6},(_,i)=>['E'+(i+1),observed(probe,i+1)]))});

test('post-review repeated invocation gives actual receipt IDs and permits a deliberate fresh execution',()=>{
  const s=state();
  const hint=repeatedReviewProbe(s,probe,scope);
  assert.deepEqual(hint.receipts,Object.keys(s.evidence));
  assert.equal(hint.executed,false);
  assert.equal(repeatedReviewProbe(s,probe,scope),null);
});

test('new input, unreviewed work and incomplete, stale or asynchronous evidence do not divert a tool call',()=>{
  for(const override of [{after:'sha256:changed'},{before:'unknown'},{complete:false},{executed:false},
    {nativeToolError:true},{exitCode:1},{jobStage:'final'},{callId:'kz-critic-1'},{arguments:{command:'different'}}]) {
    const s=state();Object.assign(s.evidence.E3,override);
    assert.equal(repeatedReviewProbe(s,probe,scope),null);
  }
  assert.equal(repeatedReviewProbe({...state(),critic:{rounds:0}},probe,scope),null);
  assert.equal(repeatedReviewProbe(state(),call('python3 measure.py --changed'),scope),null);
  assert.equal(repeatedReviewProbe(state(),{...probe,arguments:{...probe.arguments,run_in_background:true}},scope),null);
});

test('scratch source numbering is ignored only for an unchanged generated Python probe and identical results',()=>{
  const generated=i=>call("cd /tmp && cat > sample"+i+".py <<'EOF'\nprint(123)\nEOF\npython3 sample"+i+".py | sed -n '1,16p'");
  const task={state:{observed:0},planner:{queue(){},active(){return null;}}};
  for(let i=1;i<=3;i++) {
    task.state.observed++;
    observeDiagnostics(task,generated(i),observed(generated(i),i,{rawHashes:{stdout:'same',stderr:'empty'}}));
  }
  const next=generated(4);
  for(const [a,b] of [['print(123)','print(124)'],['/tmp','/app'],['1,16p','1,17p'],['python3 sample4.py','python3 sample3.py']])
    assert.equal(scratchFollowup(task,call(next.arguments.command.replace(a,b)),scope),null);
  assert.deepEqual(scratchFollowup(task,next,scope).receipts,['E1','E2','E3']);
  assert.equal(scratchFollowup(task,next,scope),null);
});

test('actual post-review and numbered scratch windows both surface repeat feedback; the variable install sequence stays eligible',async()=>{
  const fixture=JSON.parse(await readFile(new URL('loop-windows.json',import.meta.url)));
  assert.deepEqual(Object.keys(fixture.traces).sort(),['headless-terminal','path-tracing','sparql-university']);
  for(const [name,trace] of Object.entries(fixture.traces)) {
    assert.ok(trace.receipts.length>0);
    const state={evidence:{},observed:0,critic:{rounds:name==='headless-terminal'?1:0}};
    const task={state,planner:{queue(){},active(){return null;}}};
    const hits=[];
    for(const item of trace.receipts) {
      const command=fixture.commands[item.command_sha256];
      assert.equal(createHash('sha256').update(command).digest('hex'),item.command_sha256);
      const action=call(command),n=Number(item.evidence_id.slice(1));
      state.evidenceNext=n;
      const hint=scratchFollowup(task,action,item.before)??repeatedReviewProbe(state,action,item.before);
      if(hint)hits.push([n,hint.reason]);
      const row={...observed(action,n),...item};
      state.observed++;state.evidence[row.id]=row;
      observeDiagnostics(task,action,row);
    }
    if(name==='headless-terminal')assert.deepEqual(hits,[[311,'repeated_review_probe']]);
    if(name==='path-tracing')assert.deepEqual(hits,[[238,'repeated_scratch_probe']]);
    if(name==='sparql-university')assert.deepEqual(hits,[]);
  }
});
