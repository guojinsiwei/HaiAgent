// Offline integration with the real DSH AgentLoop, Bash tool and a local Python
// installation with pandas. Select Python via --python; the scripted adapter
// calls the same registered checker in three independent public workspaces.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir,mkdtemp,readFile,readdir,realpath,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {parseArgs} from 'node:util';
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
import * as plugin from '../../src/plugin.mjs';
import {dependencyState} from '../../src/workspace.mjs';

const {values}=parseArgs({options:{python:{type:'string'},write:{type:'boolean'}}});
const original=JSON.parse(await readFile(new URL('./e60-artifact.json',import.meta.url)));
const archive=JSON.parse(await readFile(new URL('../fixtures/goal-proofs.json',import.meta.url)))['bn-fit-modify'];
assert.equal(original.journal_sha256,archive.kz_sha256);
const pinned='file:'+createHash('sha256').update(String(original.original_mode)).update(original.contents).digest('hex');
assert.equal(pinned,archive.rows.E60.dependenciesBefore[original.artifact]);
assert.equal(pinned,archive.rows.E60.dependenciesAfter[original.artifact]);
const workRoot=await realpath(await mkdtemp(path.join(tmpdir(),'hld-csv-native-')));
const target=original.artifact;
const duplicate='to,from\n'+'A,U\n'.repeat(6);
const cases=[
  {name:'original',contents:original.contents,kind:'edges',unique:6},
  {name:'duplicate',contents:duplicate,kind:'edges',unique:1},
  {name:'row-only',contents:duplicate,kind:'rows',unique:1},
  {name:'submit-and-repair',contents:duplicate,kind:'edges',unique:1,submission:true}
];
const offlinePython=values.python?await realpath(values.python):null;
class TestShell extends LocalBash {
  async execute(spec) {
    const bash=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
    if(!offlinePython)return this.executeArgv(spec,[bash,'-c',spec.command]);
    // Resolve the interpreter in the sandbox without modifying the registered action.
    // Keep the path in argv so the shell never evaluates it as program text.
    const script='PYBIN=$1; shift; python3() { "$PYBIN" "$@"; }\n'+spec.command;
    return this.executeArgv(spec,[bash,'-c',script,'fixture',offlinePython.replaceAll('\\','/')]);
  }
}
function solverPanel(messages) {
  return messages.flatMap(m=>{
    if(m.source?.kind==='kz-state-update') {
      const text=m.content.find(c=>c.type==='text').text;
      return [JSON.parse(text.slice(text.indexOf('\n')+1))];
    }
    return (m.source?.sections??[]).filter(s=>s.name==='kz:evidence').map(s=>JSON.parse(s.text));
  }).at(-1);
}
async function run(item) {
  const work=path.join(workRoot,item.name),auditDir=path.join(workRoot,item.name+'-audit');
  await mkdir(work);
  await writeFile(path.join(work,target),item.contents);
  const deps=await dependencyState(work,[target]);
  const goal=structuredClone(archive.goals.G1.definition);
  if(item.kind==='rows') {
    goal.title='Check the exported rows';
    goal.acceptance='The table has exactly six rows, header to,from, and no row with U in to.';
  }
  const command=goal.verification.arguments.command.replace(/^cd \/app && /u,'');
  goal.verification.arguments.command=command;
  const dependent={id:'G2',title:'Downstream use',acceptance:'Prepare an independent analysis',targets:['downstream.txt'],depends_on:['G1']};
  const compare="python3 -c \"import pandas as pd; d=pd.read_csv('learned_dag.csv'); print(len(d.drop_duplicates()))\"";
  const sequence=[['bash',{command:'pwd',description:'Inspect the public workspace'}],['kz_update',{subgoal_plan:[goal,dependent]}],['bash',goal.verification.arguments],
    ['bash',{command:compare,description:'Independently count different records by both columns'}]];
  if(item.submission) {
    const restoredCsv=Buffer.from(original.contents,'utf8').toString('hex');
    sequence.push(null,['bash',{command:`python3 -c "from pathlib import Path; Path('learned_dag.csv').write_bytes(bytes.fromhex('${restoredCsv}'))"`,
      description:'Restore the six different public records in this fixture'}],['bash',goal.verification.arguments]);
  }
  const ctx=new Context(),panels=[],criticAttempts=[],notices=[];
  try {
    for(const service of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(service);
    await ctx.plugin(SystemPrompt,{}); await ctx.plugin(ToolRuntime,{mode:'native'});
    await ctx.plugin(LocalSubprocess); await ctx.plugin(TestShell,{cwd:work,timeoutMs:12000});
    await ctx.plugin(ShellEnv,{dshHome:path.join(workRoot,item.name+'-dsh')});
    await ctx.plugin(BashTool,{enableRunInBackground:false,promoteOnTimeout:false});
    await ctx.plugin(plugin,{workspace:work,auditDir,full:true,semanticPlannerEnabled:true,explorationEnabled:true,
      semanticReconnaissanceSteps:1,semanticRouteWindow:60,semanticPlannerCooldown:4,
      criticEnabled:!!item.submission,monitorEnabled:false,maxAdvisorCalls:0,maxRequests:18});
    await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
    let counter=0;
    class Adapter extends LlmAdapter {
      async resolveModel(provider,model){return {provider,id:model,name:model};}
      async *stream(options) {
        const role=options.sessionId.match(/:kz:(\w+):/)?.[1];
        let block,op;
        if(role==='critic' && item.submission) {
          criticAttempts.push({after_solver_calls:counter});
          block={type:'text',text:JSON.stringify({decision:'revise',reason_kind:'missing_information',
            next_step:'Inspect the remaining public requirements.',requirements:[],gaps:['Evidence for remaining requirements needs review.'],checks:[]})};
        } else if(role) {
          assert.equal(role,'semantic_planner');
          const p=JSON.parse(options.messages[0].content[0].text);
          const id=p.next_route_id;
          assert.equal(p.stage,'initial_plan');
          block={type:'text',text:JSON.stringify({
            task_model:{problem:'Review the data table',environment:'public workspace',unknowns:['Which requirements are evidenced?']},
            routes:[{id,hypothesis:'Check the saved data',mechanism:'Inspect the table',target:'the public CSV',
              steps:['inspect','verify'],progress_signal:'Measured output',abandon_when:'No new evidence',evidence_ids:[]}],
            reason:'Review observed public evidence',evidence_ids:[],selected_route_id:id,
            evaluations:[{route_id:id,suitability:1,disposition:'retain',reason:'Test directly',evidence_ids:[]}],contrast:null
          })};
        } else {
          const snapshot=solverPanel(options.messages);
          panels.push(snapshot?.subgoals??null);
          if(item.submission)for(const m of options.messages) {
            if(m.source?.kind==='kz-critic')for(const c of m.content) {
              if(c.type==='text'&&c.text.includes('"observed_problem"'))notices.push(JSON.parse(c.text));
            }
          }
          op=sequence[counter++];
          block=op?{type:'tool-call',id:'test-'+counter,name:op[0],arguments:JSON.stringify(op[1])}
            :{type:'text',text:'End of bounded native validation.'};
        }
        yield {type:'block-start',index:0,blockType:block.type};
        if(op)yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
        else yield {type:'text-delta',index:0,text:block.text};
        yield {type:'block-end',index:0,block};yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};
        yield {type:'finish',reason:{kind:op?'tool-calls':'stop'}};
      }
    }
    ctx.llm.registerAdapter(['offline-count'],new Adapter());
    const agent=await ctx.agentLoop.create('count-'+item.name,{provider:'offline-count',model:'scripted'},{cwd:work});
    let timer;
    const idle=new Promise((resolve,reject)=>{
      timer=setTimeout(()=>reject(new Error('native host timed out')),45000);
      const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});
    });
    try {
      const publicTask=item.submission?'Save the edges to learned_dag.csv. learned_dag.csv must contain exactly six edges.':goal.acceptance;
      agent.followup(createUserMessage({content:[{type:'text',text:publicTask}],source:{kind:'user'}}));
      await idle;
    } finally {clearTimeout(timer);}
    const journalName=(await readdir(auditDir)).find(n=>n.endsWith('.jsonl'));
    const events=(await readFile(path.join(auditDir,journalName),'utf8')).trim().split('\n').map(JSON.parse);
    const actions=events.filter(e=>e.event==='outcome').map(e=>e.evidence).filter(Boolean);
    const native=actions.find(e=>e.command===command), independent=actions.find(e=>e.command===compare);
    assert.equal(native?.exitCode,0,JSON.stringify(native));
    assert.equal(native.stdout.trim(),'learned_dag OK');
    assert.equal(native.dependenciesAfter[target],deps[target]);
    assert.equal(independent?.exitCode,0,JSON.stringify(independent));
    assert.equal(Number(independent.stdout.trim()),item.unique);
    assert.ok(events.some(e=>e.event==='semantic_plan_accepted'));
    assert.ok(panels[3],'the native solver must receive a panel immediately after its original check');
    const view=panels[3];
    const targetGoal=view.goals.find(g=>g.id==='G1');
    const bound=view.count_obligations?.find(c=>c.goal_id==='G1');
    if(item.kind==='edges') {
      assert.equal(bound?.source,target,JSON.stringify(view));
      assert.equal(bound.fingerprint,deps[target]);
      assert.equal(bound.rows,6);
      assert.equal(bound.distinct_records,item.unique);
      assert.equal(bound.status,item.unique===6?'confirmed':'contradicted');
      assert.ok(bound.remaining_criterion);
      assert.ok(!view.ready.includes('G2'));
      assert.notEqual(targetGoal.status,'local_check_passed');
      assert.equal(events.filter(e=>e.event==='artifact_count_measurement').length,item.submission?2:1);
    } else {
      assert.equal(bound,undefined);
      assert.equal(targetGoal.status,'local_check_passed');
      assert.ok(view.ready.includes('G2'));
      assert.equal(events.filter(e=>e.event==='artifact_count_measurement').length,0);
    }
    let submission;
    if(item.submission) {
      const conflicts=events.filter(e=>e.event==='completion_public_count_conflict');
      assert.equal(conflicts.length,1,JSON.stringify({conflicts,at_first_submit:panels[4]?.count_obligations,criticAttempts}));
      const issue=conflicts[0].issues[0];
      assert.equal(issue.fingerprint,deps[target]);assert.equal(issue.rows,6);assert.equal(issue.distinct_records,1);
      assert.ok(notices.some(n=>n.observed_problem?.some?.(p=>p.evidence_id===issue.evidence_id && p.distinct_records===1)));
      const after=panels.find(p=>p?.count_obligations?.some(o=>o.source===target&&o.status==='confirmed'));
      const fixed=after?.count_obligations.find(o=>o.source===target);
      assert.equal(fixed?.distinct_records,6);assert.notEqual(fixed.fingerprint,issue.fingerprint);
      assert.ok(criticAttempts.length>0 && criticAttempts.every(r=>r.after_solver_calls>=8),JSON.stringify(criticAttempts));
      submission={public_count_hold:issue,holds:conflicts.length,counterexample_delivered:true,
        corrected_fingerprint:fixed.fingerprint,corrected_distinct_records:fixed.distinct_records,
        scripted_critic_calls_before_repair:0,scripted_critic_calls_after_repair:criticAttempts.length,provider_calls:0};
    }
    return {test_case:item.name,local_target_fingerprint:deps[target],historical_target_fingerprint:item.name==='original'?pinned:null,
      local_ordinal:native.id,registered_check_stdout:native.stdout.trim(),
      solver_after_registered_check:{goals:view.goals,ready:view.ready,count_obligation:bound??null},
      independent_native_probe:independent.id,independent_distinct_records:item.unique,...(submission?{submission}:{})};
  } finally {await ctx.fiber.dispose();}
}
const results=[];
for(const item of cases)results.push(await run(item));
const result={origin:original.journal_sha256,semantics:'DSH production plugin, actual local Python/pandas checker and standalone independent drop_duplicates measurement; scripted roles, four independent workspaces, no provider requests. Only the fixed /app directory prefix is removed from the archived checker.',results};
if(values.write)await writeFile(new URL('./native-host-results.json',import.meta.url),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(results.map(r=>({name:r.test_case,view:r.solver_after_registered_check,measured:r.independent_distinct_records}))));
