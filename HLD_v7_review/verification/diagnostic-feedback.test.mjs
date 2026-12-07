import assert from 'node:assert/strict';
import test from 'node:test';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {extractOutcome} from '../src/terminal.mjs';

// Paths, outputs and terminal invocation from repaired8 E285/E286. The
// generated source is shortened; no historical command is executed here.
const scratch=n=>'cd /app && cat > /tmp/dbg'+n+'.c <<\'EOF\'\nint main(){return 0;}\nEOF\n'+
  'gcc -O0 -o /tmp/dbg'+n+' /tmp/dbg'+n+'.c && /tmp/dbg'+n+' < /tmp/input1';
const observed=(stdout,exitCode=0)=>({executed:true,complete:true,exitCode,stdout,stderr:''});
const scope='unknown:dynamic_command_state';
function fixture() {
  const task=new FullTask({workspace:'/app',semanticPlannerEnabled:true}),policy=new Policy();
  const planner=task.planner;
  for(const id of ['D1','D2'])planner.state.routes.push({id,steps:['exercise the original entry point','compare exact output'],
    progress_signal:'produce a round-trip observation',status:'ready',executions:0,complete_observations:0,
    evidence_ids_observed:[],memory_use:[]});
  planner.select('D1',0,{reason:'initial'});
  let serial=0;
  const call=command=>({name:'bash',callId:'diag-'+(++serial),arguments:{command}});
  const run=(command,stdout='j=0\nexit=0\n1\n',before=scope,after=scope)=>{
    const c=call(command);
    planner.dispatch(c);
    return task.observe(c,observed(stdout),before,after,{},{},policy,'replayed').row;
  };
  return {task,planner,policy,run,decision:command=>task.before(call(command),policy,scope,{})};
}
test('renamed scratch diagnostics preserve real receipts and direct a changed route to its planned target',()=>{
  const {task,planner,policy,run,decision}=fixture();
  run(scratch(201));run(scratch(202));
  assert.equal(run(scratch(203)).repeatedScratchProbe.count,3);
  assert.equal(planner.state.pending.kind,'repeated_observation_loop');
  planner.select('D2',3,{reason:'probe original program'});
  const hint=decision(scratch(204));
  assert.deepEqual(hint.receipts,['E1','E2','E3']);
  assert.equal(hint.previous_route,'D1');
  assert.equal(hint.active_route,'D2');
  assert.equal(hint.executed,false);
  assert.match(hint.next_planned_step,/original entry point/);
  assert.equal(decision(scratch(204)).allowed,true);
  assert.equal(run(scratch(204)).semanticRoute,'D2');
  assert.equal(task.panel(policy).result.scratch_probe.count,4);
  assert.equal(decision(scratch(205)).allowed,true);
  const restored=new FullTask(task.config,task.snapshot());
  assert.equal(restored.state.scratchProbe.count,4);
  assert.equal(restored.state.scratchPrompt.last,'E3');
});
test('different inputs, generated programs, outputs and known worktree edits keep independent evidence',()=>{
  const {run,decision}=fixture();
  run(scratch(201));run(scratch(202));run(scratch(203));
  for(const command of [scratch(204).replace('input1','input2'),scratch(204).replace('return 0','return 1'),
    scratch(204).replace(' -O0 ',' -O1 '),'cat /tmp/dbg204.c','/tmp/dbg204 < /tmp/input1']) {
    assert.equal(decision(command).allowed,true,command);
  }
  assert.equal(run(scratch(204),'different output').repeatedScratchProbe,undefined);
  assert.equal(run(scratch(205),'different output','sha256:old','sha256:new').repeatedScratchProbe,undefined);
});
test('the interpreter reproducer survives intervening work and retains an exit-zero diagnostic as reported',()=>{
  const {task,run,policy,planner}=fixture();
  const probe='python3 interp.py eval.scm < /tmp/stdin1.txt';
  const wrapper=probe+'; echo "EXIT=$?"';
  const message='[RECURSION] Deep recursion detected! Last expression: \'car\'\nUnexpected error: Recursion limit exceeded\nEXIT=0\n';
  for(let i=0;i<3;i++) {
    const row=run('cd /app && echo update'+i+'\n'+wrapper,message,'sha256:v'+i,'sha256:v'+(i+1));
    assert.equal(row.checkStatus,'runtime_diagnostic_reported');
    assert.equal(row.clean,false);
    assert.equal(row.failureObserved,false);
  }
  assert.equal(planner.state.pending.kind,'repeated_runtime_diagnostic');
  run('ls','eval.scm');
  const witness=task.panel(policy).result.runtime_witness;
  assert.deepEqual(witness.receipts,['E1','E2','E3']);
  assert.equal(witness.invocation,probe);
  assert.equal(witness.reported,'Unexpected error: Recursion limit exceeded');
  run(wrapper,'expected value\nEXIT=0');
  assert.equal(task.panel(policy).result.runtime_witness,undefined);
  assert.equal(extractOutcome({command:'cat run.log'},observed(message)).reportedDiagnostic,undefined);
});
