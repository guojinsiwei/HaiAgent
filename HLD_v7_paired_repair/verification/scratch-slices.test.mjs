import assert from 'node:assert/strict';
import test from 'node:test';
import {observeDiagnostics,scratchFollowup} from '../src/diagnostic-feedback.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';

const scope='sha256:original';
function fixture() {
  const queues=[];
  const task={state:{observed:0},planner:{queue:(kind,ids)=>queues.push({kind,ids}),active:()=>null}};
  const call=(n,selector="awk 'NR>=1 && NR<=8'",label='sample '+n)=>{
    const stem='/tmp/sample'+n;
    const command="cd /app && cat > "+stem+".c <<'EOF'\nint main(){return 0;}\nEOF\n"+
      'gcc -O2 -o '+stem+' '+stem+'.c && '+stem+' > '+stem+'.txt 2>&1; '+selector+' '+stem+'.txt | cut -c1-300';
    return {name:'bash',callId:'sample-'+n,arguments:{command,description:label}};
  };
  const observe=(c,stdout='rows',before=scope,after=scope)=>{
    const row={id:'E'+(++task.state.observed),executed:true,complete:true,exitCode:0,before,after,rawHashes:{stdout,stderr:'empty'}};
    observeDiagnostics(task,c,row);
    return row;
  };
  return {task,queues,call,observe};
}

test('rotating numeric slices corroborate only their own prior observations',()=>{
  const {task,queues,call,observe}=fixture();
  for(let i=1;i<=3;i++){
    observe(call(i*2));
    observe(call(i*2+1,"sed -n '4p'"));
  }
  assert.deepEqual(queues.map(q=>q.ids),[['E1','E3','E5'],['E2','E4','E6']]);
  const next=call(20);
  assert.deepEqual(scratchFollowup(task,next,scope).receipts,['E1','E3','E5']);
  // Explicitly requesting the same execution again remains available.
  assert.equal(scratchFollowup(task,next,scope),null);
  assert.equal(scratchFollowup(task,call(22,"sed -n '9p'"),scope),null);
  for(const transform of [
    s=>s.replace('return 0','return 1'),
    s=>s.replace('-c1-300','-c2-300'),
    s=>s.replaceAll('/tmp/sample20.txt','/app/deliver.txt'),
    s=>s.replace("NR>=1 && NR<=8","NR>=1 {system(\"env\")}"),
    s=>s+' && cp /tmp/sample20.txt /app/output',
  ]){
    const different=call(20);
    different.arguments.command=transform(different.arguments.command);
    assert.equal(observe(different).repeatedScratchProbe,undefined);
  }
});

test('changing measured values, workspace or the underlying input keeps old samples from triggering a prompt',()=>{
  const {task,call,observe}=fixture();
  observe(call(1));observe(call(2));observe(call(3));
  assert.equal(scratchFollowup(task,call(4),'sha256:edit'),null);
  assert.equal(observe(call(4),'improved').repeatedScratchProbe,undefined);
  assert.equal(scratchFollowup(task,call(5),scope),null);
  const c=call(5);
  c.arguments.command=c.arguments.command.replace('int main(){return 0;}','int main(){return other_input();}');
  assert.equal(observe(c,'improved').repeatedScratchProbe,undefined);
});

test('the normal task entry points deliver a bounded hint across scratch basenames and admit the next real check',()=>{
  const {call}=fixture(),task=new FullTask({workspace:'/app'}),policy=new Policy();
  const next=n=>{
    const c=call(4,"sed -n '2p'");
    c.callId='generated-'+n;
    c.arguments.command=c.arguments.command.replaceAll('sample4',String.fromCharCode(97+n)+'4');
    return c;
  };
  const native={executed:true,complete:true,exitCode:0,stdout:'rows',stderr:''};
  for(let i=0;i<3;i++)task.observe(next(i),native,scope,scope,{},{},policy,'native');
  assert.equal(task.before(next(3),policy,scope).reason,'repeated_scratch_probe');
  assert.ok(task.before(next(3),policy,scope).allowed);
  const check={name:'bash',callId:'real-check',arguments:{command:'python3 compare.py actual expected'}};
  assert.ok(task.before(check,policy,scope).allowed);
  for(let i=3;i<15;i++){
    assert.ok(task.before(next(i),policy,scope).allowed);
    task.observe(next(i),native,scope,scope,{},{},policy,'native');
  }
  assert.equal(task.before(next(15),policy,scope).reason,'repeated_scratch_probe');
});
