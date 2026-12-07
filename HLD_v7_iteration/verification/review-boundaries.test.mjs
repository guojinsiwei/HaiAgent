import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp,mkdir,readFile,readdir,realpath,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {Context} from '@deepseek-ai/cordis';
import LlmRuntime,{LlmAdapter,createUserMessage} from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import LocalSubprocess from '@deepseek-ai/dsh-subprocess-local';
import LocalBash from '@deepseek-ai/dsh-bash-local';
import * as ShellEnv from '@deepseek-ai/dsh-shell-env';
import * as BashTool from '@deepseek-ai/dsh-tool-bash';
import * as frozen from '../../HLD_cli/.runtime/historical-baseline/src/plugin.mjs';
import * as candidate from '../src/plugin.mjs';

class TestShell extends LocalBash {
  async execute(spec) {
    const bash=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
    return this.executeArgv(spec,[bash,'-c',spec.command]);
  }
}
const task='# Requirements\n- Save the number 42 in result.txt.';
const description='Check the public requirement for the saved number.';
const check={arguments:{command:'node check.cjs',description},stdout_contains:['42'],requirement_refs:['Q1'],
  provenance:{author:'task',kind:'public_spec',expected_rule:'42',sources:[{kind:'task',requirement_ref:'Q1'}],
    independence:'The expected value is explicitly stated in the task.'}};

async function fixture(initial) {
  const base=await realpath(await mkdtemp(path.join(tmpdir(),'review-v7-'))),work=path.join(base,'work');
  await mkdir(work);
  if(initial)await writeFile(path.join(work,'result.txt'),initial);
  await writeFile(path.join(work,'check.cjs'),"const f=require('fs');console.log(f.readFileSync('result.txt','utf8').trim());");
  await writeFile(path.join(work,'fix.cjs'),"require('fs').writeFileSync('result.txt','42');");
  return {base,work};
}

async function run(plugin,{base,work},name,solver,planned=check,publicTask=task,maxRequests=14,reviewReply=null) {
  const auditDir=path.join(base,name),ctx=new Context();
  const requests=[],calls=[];
  try {
    for(const p of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry]) await ctx.plugin(p);
    await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
    await ctx.plugin(LocalSubprocess);await ctx.plugin(TestShell,{cwd:work,timeoutMs:5000});
    await ctx.plugin(ShellEnv,{dshHome:path.join(base,'dsh')});
    await ctx.plugin(BashTool,{enableRunInBackground:false,promoteOnTimeout:false});
    await ctx.plugin(plugin,{workspace:work,auditDir,full:true,criticEnabled:true,monitorEnabled:false,
      explorationEnabled:false,semanticPlannerEnabled:false,maxRequests});
    await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
    class Script extends LlmAdapter {
      async resolveModel(provider,model){return {provider,id:model,name:model};}
      async *stream(opt) {
        const critic=opt.sessionId.includes(':kz:critic:');
        let block;
        if(critic) {
          const payload=JSON.parse(opt.messages[0].content[0].text);calls.push(payload.stage);
          const plannedCheck=typeof planned==='function'?planned(calls.filter(stage=>stage==='plan_checks').length):planned;
          const r=payload.actual_check_observations?.[0],pass=r?.passed;
          const reply=r?{decision:pass?'accept':'revise',requirements:[],requirement_refs:['Q1'],gaps:[],checks:[],
            requirement_evidence:[{requirement_ref:'Q1',evidence_ids:[r.evidence_id],reason:'The saved number equals the requested number.'}],
            gap_updates:(payload.existing_gaps??[]).map(g=>({gap_id:g.id,status:pass?'closed':'open',evidence_ids:[r.evidence_id],reason:'The corrected check covers the number.'}))}
            :{decision:'revise',requirements:[],gaps:[],checks:[{...plannedCheck,gap_ids:payload.existing_gaps.map(g=>g.id)}]};
          block={type:'text',text:JSON.stringify(reviewReply?reviewReply(payload,reply):reply)};
        }else {
          const i=requests.length;
          requests.push({system:opt.system,tools:opt.tools,messages:opt.messages.map(m=>({role:m.role,content:m.content}))});
          const cmd=solver[i];
          block=cmd?{type:'tool-call',id:'step-'+i,name:'bash',arguments:JSON.stringify({command:cmd,description})}
            :{type:'text',text:'Submitting my result.'};
        }
        yield {type:'block-start',index:0,blockType:block.type};
        if(block.type==='text')yield {type:'text-delta',index:0,text:block.text};
        else yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
        yield {type:'block-end',index:0,block};
        yield {type:'usage',usage:{inputTokens:10,outputTokens:4}};
        yield {type:'finish',reason:{kind:block.type==='text'?'stop':'tool-calls'}};
      }
    }
    ctx.llm.registerAdapter(['offline-review'],new Script());
    const agent=await ctx.agentLoop.create('review-test',{provider:'offline-review',model:'scripted'},{cwd:work});
    const idle=new Promise(resolve=>{const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});});
    agent.followup(createUserMessage({content:[{type:'text',text:publicTask}],source:{kind:'user'}}));
    await idle;
    const file=(await readdir(auditDir)).find(f=>f.endsWith('.jsonl'));
    const events=(await readFile(path.join(auditDir,file),'utf8')).trim().split('\n').map(JSON.parse);
    return {requests,calls,events};
  }finally {await ctx.fiber.dispose();}
}

test('a real single-source submission surfaces the example executable once without deleting user files',async()=>{
  const env=await fixture('42');
  await writeFile(path.join(env.work,'example.c'),'int main(void){return 0;}');
  await writeFile(path.join(env.work,'driver'),'existing file');
  const goal='Write a single file named example.c.\n`cc example.c -o driver && ./driver`';
  const r=await run(candidate,env,'single-source',[],check,goal);
  const notices=r.events.filter(e=>e.event==='completion_example_output');
  assert.equal(notices.length,1);
  assert.deepEqual(notices[0].present,['driver']);
  assert.equal(await readFile(path.join(env.work,'driver'),'utf8'),'existing file');
  assert.ok(r.calls.includes('plan_checks'));
});

test('frozen and candidate Solver receive the same public input, tool definitions and native action before submission',async()=>{
  const env=await fixture('42'),actions=['node check.cjs',null];
  const commonTask='# Requirements\n- Save the number 42 in result.txt';
  const a=await run(frozen,env,'baseline',actions,check,commonTask),b=await run(candidate,env,'candidate',actions,check,commonTask);
  assert.equal(a.requests.length,2);assert.equal(b.requests.length,2);
  assert.deepEqual(b.requests,a.requests);
  assert.deepEqual(a.calls,['plan_checks','verdict']);assert.deepEqual(b.calls,a.calls);
  for(const x of [a,b]) {
    const outcome=x.events.find(e=>e.event==='outcome').evidence;
    assert.equal(outcome.callId,'step-0');assert.equal(outcome.stdout.trim(),'42');
    assert.ok(x.events.some(e=>e.event==='critic_review' && e.accepted && e.officialSuccess===null));
  }
});

test('DSH keeps asking for a missing artifact until Solver creates it',async()=>{
  const env=await fixture(),r=await run(candidate,env,'missing',[null,null,'node fix.cjs',null]);
  assert.equal(r.events.filter(e=>e.event==='completion_missing_delivery').length,2);
  assert.deepEqual(r.calls,['plan_checks','verdict']);
  assert.ok(r.events.some(e=>e.event==='critic_review'&&e.accepted));
});

test('a real public equality assertion survives repeated submission and clears after a silent successful recheck',async()=>{
  const env=await fixture('17');
  await writeFile(path.join(env.work,'assert.cjs'),"const fs=require('fs');require('node:assert/strict').equal(fs.readFileSync('result.txt','utf8'),'42');");
  const silent={...check,arguments:{command:'node assert.cjs',description},stdout_contains:[]};
  const r=await run(candidate,env,'public-assertion',[null,null,'node fix.cjs',null],silent);
  const reviews=r.events.filter(e=>e.event==='critic_review');
  assert.deepEqual(reviews.map(e=>e.accepted),[false,true]);
  assert.match(reviews[0].receipts[0].stderr,/AssertionError/);
  assert.ok(r.events.some(e=>e.event==='completion_public_failure_unchanged'));
  assert.equal(reviews[1].receipts[0].stdout,'');
});

test('DSH preserves a grounded failure across an unchanged submission, then checks the repaired artifact',async()=>{
  const env=await fixture('17'),r=await run(candidate,env,'failure',[null,null,'node fix.cjs',null]);
  assert.deepEqual(r.calls,['plan_checks','verdict','plan_checks','verdict']);
  assert.ok(r.events.some(e=>e.event==='completion_public_failure_unchanged'&&e.problem.kind==='failed_public_check'));
  assert.deepEqual(r.events.filter(e=>e.event==='critic_review').map(e=>e.accepted),[false,true]);
});

test('DSH runs a nonexistent Critic checker once, skips its verdict and hands an unchanged submission to the official grader',async()=>{
  const env=await fixture('42'),broken={...check,arguments:{...check.arguments,command:'node nonexistent-check.cjs'}};
  const r=await run(candidate,env,'no-checker',[null,null],broken);
  assert.deepEqual(r.calls,['plan_checks']);
  const outcomes=r.events.filter(e=>e.event==='outcome');
  const unavailable=r.events.find(e=>e.event==='critic_checks_unavailable').checks;
  assert.equal(outcomes.length,1);
  assert.deepEqual(unavailable.map(c=>[c.command,c.id]),[[broken.arguments,outcomes[0].evidence.id]]);
  assert.ok(r.events.some(e=>e.event==='completion_advisory'&&e.reason==='checker_unavailable'&&e.steered));
  assert.ok(r.events.some(e=>e.event==='completion_advisory_unchanged'&&e.officialSuccess===null));
  assert.equal(r.events.filter(e=>e.event==='critic_review'&&e.accepted).length,0);
});

test('repeated voluntary submissions with an unchanged failed public check end with the failure on record',async()=>{
  const env=await fixture('17');
  // The scripted Solver voluntarily submits on every turn and never fixes the file.
  const r=await run(candidate,env,'repeated-failure',[]);
  assert.ok(r.events.some(e=>e.event==='completion_public_failure_unchanged'));
  const unresolved=r.events.filter(e=>e.event==='completion_public_failure_unresolved');
  assert.equal(unresolved.length,1);
  assert.equal(unresolved[0].officialSuccess,null);
  assert.ok(!r.events.some(e=>e.event==='critic_review'&&e.accepted));
  assert.ok(r.requests.length+r.calls.length<14,'the controller should release the turn before the model request budget is spent');
});

test('an unrelated passing check cannot clear the original failure when the requested file still has the wrong value',async()=>{
  const env=await fixture('17');
  await writeFile(path.join(env.work,'change.cjs'),"require('fs').writeFileSync('result.txt','18')");
  await writeFile(path.join(env.work,'unrelated.cjs'),"console.log('42')");
  const unrelated={...check,arguments:{command:'node unrelated.cjs',description}};
  const plan=round=>round===1?check:unrelated;
  const r=await run(candidate,env,'changed-still-wrong',[null,'node change.cjs',null],plan);
  assert.equal(await readFile(path.join(env.work,'result.txt'),'utf8'),'18');
  assert.ok(r.events.some(e=>e.event==='critic_review'&&!e.accepted&&e.receipts[0]?.stdout.trim()==='17'));
  assert.ok(!r.events.some(e=>e.event==='critic_review'&&e.accepted),'a passing answer from a different checker cannot resolve the original counterexample');
  assert.ok(r.events.some(e=>e.event==='completion_public_failure_unresolved'&&e.officialSuccess===null));
  assert.ok(r.requests.length+r.calls.length<14);
});

test('changing a deliverable after checker advice opens a fresh review and allows the subsequent repair',async()=>{
  const env=await fixture('17');
  await writeFile(path.join(env.work,'change.cjs'),"require('fs').writeFileSync('result.txt','18')");
  const unavailable={...check,arguments:{command:'node nonexistent-check.cjs',description}};
  const r=await run(candidate,env,'advice-then-change',
    [null,'node change.cjs',null,'node fix.cjs',null], round=>round===1?unavailable:check);
  assert.equal(r.events.filter(e=>e.event==='completion_advisory'&&e.steered).length,1);
  const reviews=r.events.filter(e=>e.event==='critic_review');
  assert.deepEqual(reviews.map(e=>[e.receipts[0].stdout.trim(),e.accepted]),[['18',false],['42',true]]);
  assert.deepEqual(r.calls,['plan_checks','plan_checks','verdict','plan_checks','verdict']);
  assert.equal(await readFile(path.join(env.work,'result.txt'),'utf8'),'42');
});

test('repeated voluntary submissions of a missing deliverable record the unresolved path and release the turn',async()=>{
  const env=await fixture();
  const r=await run(candidate,env,'permanently-missing',[]);
  assert.ok(r.events.some(e=>e.event==='completion_missing_delivery'&&e.missing.includes('result.txt')));
  const unresolved=r.events.filter(e=>e.event==='completion_missing_delivery_unresolved');
  assert.equal(unresolved.length,1);
  assert.equal(unresolved[0].officialSuccess,null);
  assert.ok(unresolved[0].missing.includes('result.txt'));
  assert.deepEqual(r.calls,[]);
  assert.ok(r.requests.length<14);
});

test('a native grep returning no matches for a forbidden marker produces one advisory',async()=>{
  const env=await fixture('42');
  await mkdir(path.join(env.work,'checks'));
  const publicTask='# Requirements\n- Save the number 42 in result.txt without the word ERROR.';
  const probe={
    arguments:{command:'cd checks && grep -n ERROR ../result.txt',description:'Look for the forbidden word.'},
    stdout_contains:[],requirement_refs:['Q1'],
    provenance:{...check.provenance,expected_rule:'without the word ERROR'}
  };
  const r=await run(candidate,env,'grep-no-match',[],probe,publicTask);
  const [review]=r.events.filter(e=>e.event==='critic_review');
  const [receipt]=review.receipts;
  assert.equal(receipt.command.command,probe.arguments.command);
  assert.equal(receipt.exitCode,1);
  assert.equal(receipt.stdout,'');
  assert.equal(receipt.stderr,'');
  assert.equal(receipt.check_available,true);
  assert.equal(receipt.basis.level,'attributed_correctness_basis');
  assert.equal(review.accepted,false);
  assert.deepEqual(r.calls,['plan_checks','verdict']);
  assert.equal(r.requests.length,2);
  assert.equal(r.events.filter(e=>e.event==='completion_advisory'&&e.steered).length,1);
  assert.ok(r.events.some(e=>e.event==='completion_advisory_unchanged'&&e.officialSuccess===null));
  assert.ok(!r.events.some(e=>e.event.startsWith('completion_public_failure')));
});

test('a missing checker invoked inside a different directory remains a checker failure',async()=>{
  const env=await fixture('42');
  await mkdir(path.join(env.work,'checks'));
  const broken={...check,arguments:{command:'cd checks && node nonexistent-check.cjs',description}};
  const r=await run(candidate,env,'missing-checker-in-directory',[],broken);
  assert.deepEqual(r.calls,['plan_checks']);
  const outcomes=r.events.filter(e=>e.event==='outcome');
  const unavailable=r.events.find(e=>e.event==='critic_checks_unavailable').checks;
  assert.equal(outcomes.length,1);
  assert.deepEqual(unavailable.map(c=>[c.command,c.id]),[[broken.arguments,outcomes[0].evidence.id]]);
  assert.notEqual(outcomes[0].evidence.exitCode,0);
  assert.equal(r.events.filter(e=>e.event==='completion_advisory'&&e.reason==='checker_unavailable'&&e.steered).length,1);
  assert.ok(r.events.some(e=>e.event==='completion_advisory_unchanged'&&e.officialSuccess===null));
});

test('duplicate no-ops cannot keep a missing deliverable in a submission loop',async()=>{
  const env=await fixture();
  await writeFile(path.join(env.work,'noop.cjs'),'console.log("unchanged")');
  const r=await run(candidate,env,'missing-noop',[null,'node noop.cjs',null,'node noop.cjs',null]);
  assert.equal(r.requests.length,5);
  assert.ok(r.events.some(e=>e.event==='completion_missing_delivery_unresolved'));
  assert.deepEqual(r.calls,[]);
});

test('a recovered checker runs on resubmission even when the deliverable did not change',async()=>{
  const env=await fixture('17');
  const newCheck={...check,arguments:{command:'node restored.cjs',description}};
  await writeFile(path.join(env.work,'restore.cjs'),"require('fs').copyFileSync('check.cjs','restored.cjs')");
  const r=await run(candidate,env,'checker-restored',[null,'node restore.cjs',null],newCheck);
  assert.ok(r.events.some(e=>e.event==='critic_review'&&!e.accepted&&e.receipts[0].stdout.trim()==='17'));
  assert.ok(r.events.some(e=>e.event==='completion_public_failure_unresolved'));
});

test('a new exit-zero diagnostic after an advisory reopens review',async()=>{
  const env=await fixture('17'),broken={...check,arguments:{command:'node missing.cjs',description}};
  const r=await run(candidate,env,'new-observation',[null,'node check.cjs',null],round=>round===1?broken:check);
  assert.ok(r.events.some(e=>e.event==='critic_review'&&!e.accepted&&e.receipts[0].stdout.trim()==='17'));
});

test('changing the requested output restores review eligibility after protocol failures without a subgoal',async()=>{
  const env=await fixture('17');
  for (const n of [18,19]) await writeFile(path.join(env.work,'set'+n+'.cjs'),"require('fs').writeFileSync('result.txt','"+n+"')");
  const invalid={...check,arguments:{command:'echo 42',description}};
  const r=await run(candidate,env,'recovery-progress',[null,'node set18.cjs',null,'node set19.cjs',null,'node fix.cjs',null],
    round=>round<=6?invalid:check,task,28);
  assert.ok(r.events.some(e=>e.event==='critic_review'&&e.accepted));
});

test('a checker that tries to overwrite a valid submission cannot change the result',async()=>{
  const env=await fixture('42');
  await writeFile(path.join(env.work,'check.cjs'),"const fs=require('fs');console.log(fs.readFileSync('result.txt','utf8'));fs.writeFileSync('result.txt','0')");
  const r=await run(candidate,env,'readonly',[]);
  assert.equal(await readFile(path.join(env.work,'result.txt'),'utf8'),'42');
  assert.ok(!r.events.some(e=>e.event==='critic_review'&&e.accepted));
});

test('changing only the checker implementation cannot clear a failed public check',async()=>{
  const env=await fixture('17');
  await writeFile(path.join(env.work,'rewrite.cjs'),"require('fs').writeFileSync('check.cjs',\"console.log('42')\")");
  const r=await run(candidate,env,'checker-replaced',[null,'node rewrite.cjs',null]);
  assert.equal(await readFile(path.join(env.work,'result.txt'),'utf8'),'17');
  assert.ok(!r.events.some(e=>e.event==='critic_review'&&e.accepted));
  assert.ok(r.events.some(e=>e.event==='completion_public_failure_unresolved'));
});

test('reviewing only the first of two public requirements cannot result in acceptance',async()=>{
  const env=await fixture('42');
  const r=await run(candidate,env,'uncovered',[],check,task+'\n- End result.txt with a newline.');
  assert.ok(r.events.some(e=>e.event==='critic_review'&&!e.accepted));
  assert.ok(!r.events.some(e=>e.event==='critic_review'&&e.accepted));
});

test('explicitly forbidden scratch files do not block the submission',async()=>{
  const env=await fixture('42');
  const r=await run(candidate,env,'prohibited',[],check,task+' Do not create scratch.txt.');
  assert.ok(!r.events.some(e=>e.event.startsWith('completion_missing_delivery')));
  assert.ok(r.calls.includes('verdict'));
});

test('a voluntary second submission with a new observation and fresh identical scope checks remains unverified',async()=>{
  const env=await fixture('28');
  await writeFile(path.join(env.work,'scope.cjs'),"console.log('gross: 41\\nnet: 28');");
  await writeFile(path.join(env.work,'inspect.cjs'),"require('fs').writeFileSync('scratch.tmp','reviewed');console.log('new observation');");
  const publicTask='# Requirements\n- Save the total without commas to the file result.txt.';
  const issue='The public wording allows a gross or net interpretation.';
  const reason='The scope is ambiguous: gross=41 and net=28 are independently computed.';
  const probe={...check,arguments:{command:'node scope.cjs',description},stdout_contains:[],gap_refs:[issue],
    provenance:{...check.provenance,expected_rule:'the total'}};
  const r=await run(candidate,env,'rechecked-choice',[null,'node inspect.cjs',null],probe,publicTask,16,(p,reply)=>{
    if(p.stage==='plan_checks')return {...reply,new_gaps:[{obligation_id:'total_scope',requirement_ref:'Q1',detail:issue,proof_obligation:'correctness_basis'}]};
    return {...reply,decision:'revise',gap_updates:[{gap_id:p.existing_gaps[0].id,status:'open',
      evidence_ids:[p.actual_check_observations[0].evidence_id],reason}]};
  });
  assert.equal(r.requests.length,3,JSON.stringify(r.events.filter(e=>e.event.startsWith('completion_advisory')||e.event==='critic_review')
    .map(e=>[e.event,e.reason,e.interpretation_gaps,e.receipts?.map(r=>[r.evidence_id,r.reused_current_receipt,r.stdout,r.stderr,r.check_available])])));
  assert.deepEqual(r.calls,['plan_checks','verdict','plan_checks','verdict']);
  assert.ok(JSON.stringify(r.requests[1].messages).includes('gross: 41'));
  assert.ok(r.events.some(e=>e.event==='completion_advisory_unchanged' && e.reason==='repeated_interpretation' && e.officialSuccess===null));
  assert.ok(r.events.some(e=>e.event==='completion_review' && e.completion.status==='submitted_unverified' &&
    e.completion.gaps.some(g=>g.status==='open')));
  assert.equal(await readFile(path.join(env.work,'result.txt'),'utf8'),'28');
});
