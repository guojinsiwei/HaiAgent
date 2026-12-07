import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp,mkdir,writeFile,readFile,readdir,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {Context} from '@deepseek-ai/cordis';
import LlmRuntime from '@deepseek-ai/dsh-llm';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import {Session} from '@deepseek-ai/dsh-session';
import {createScope} from '@deepseek-ai/dsh-scope';
import * as plugin from '../src/plugin.mjs';
import {matchedForegroundReceipt,repeatedOutputView} from '../src/diagnostic-feedback.mjs';

test('the real DSH pipeline executes a side effect each time and stores raw results even when the displayed copy is folded',async t=>{
  const dir=await mkdtemp(path.join(tmpdir(),'hld-repeat-')),workspace=path.join(dir,'work'),auditDir=path.join(dir,'audit');
  t.after(()=>rm(dir,{recursive:true,force:true}));await mkdir(workspace);
  const ctx=new Context();t.after(()=>ctx.fiber.dispose());
  await ctx.plugin(LlmRuntime);await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
  const output='independent sample\n'.repeat(50),counter=path.join(dir,'counter');
  let n=0;
  ctx.tools.register({name:'bash',description:'Receipt fixture with an externally observable side effect',
    parameters:{type:'object',additionalProperties:true},output:{schema:{type:'object',additionalProperties:true},
      render:(_a,v)=>[{type:'text',text:v.stdout.text}]},execute:async()=>{
      await writeFile(counter,String(++n));
      return {kind:'foreground',exitCode:0,stdout:{text:n===4?'different':output,truncated:false},stderr:{text:'',truncated:false}};
    }});
  await ctx.plugin(plugin,{workspace,auditDir,full:true,semanticPlannerEnabled:false,monitorEnabled:false,criticEnabled:false,explorationEnabled:false});
  const session=Session.create('view-test'),agent={id:session.id,session,ctx:createScope(ctx,{}).ctx};
  for(let i=1;i<=4;i++) {
    const r=await ctx.tools.execute({name:'bash',arguments:{command:'python3 inspect.py',description:'sample '+i},callId:'native-'+i,
      agent,signal:new AbortController().signal});
    assert.equal(r.isError,false,JSON.stringify(r));
    assert.equal(r.value.stdout.text,i===4?'different':output);
    if(i===3)assert.match(r.content[0].text,/3 consecutive runs.*id=E1/u);
    else assert.equal(r.content[0].text,i===4?'different':output);
  }
  assert.equal(await readFile(counter,'utf8'),'4');
  const evidence=(await readdir(auditDir)).find(n=>n.endsWith('-evidence'));
  const raw=JSON.parse(await readFile(path.join(auditDir,evidence,'E3.json'),'utf8'));
  assert.equal(raw.native.content[0].text,output);
  assert.equal(raw.evidence.stdout,output);
});

test('changed inputs, worktrees, streams, status, partial and background jobs retain their full presentation',()=>{
  const row={id:'E3',tool:'bash',callId:'a',arguments:{command:'python test.py',timeoutMs:50},
    exitCode:0,nativeToolError:false,executed:true,complete:true,rawHashes:{stdout:'one',stderr:'two'},
    before:'sha256:x',after:'sha256:x'};
  for(const diff of [{after:'sha256:y'},{before:'unknown',after:'unknown'},{arguments:{...row.arguments,timeoutMs:80}},
    {arguments:{command:'python test.py changed'}},{complete:false},{executed:false},{nativeToolError:true},{exitCode:1},
    {jobStage:'final'},{arguments:{...row.arguments,run_in_background:true}},{callId:'kz-critic-1'},
    {rawHashes:{stdout:'one',stderr:'different'}}])assert.equal(matchedForegroundReceipt(row,{...row,...diff}),null);
  assert.equal(repeatedOutputView({count:4,first:'E1'},[{type:'image',url:'fixture'}]),undefined);
  assert.equal(repeatedOutputView({count:4,first:'E1'},[{type:'text',text:'short answer'}]),undefined);
});
