/** Replay archived decisions through the actual Controller and native DSH loop.
 * No real tool body or provider is installed. Fixed playback cannot prove that
 * a model changes its mind; paired request snapshots support a separate live test.
 */
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import {isDeepStrictEqual,parseArgs} from 'node:util';
import {LlmAdapter,createUserMessage} from '@deepseek-ai/dsh-llm';
import {createKernel,apply,UsageLedger,extractiveCheckpoint} from '../src/dsh.mjs';
import {Controller,probeKey} from '../src/core.mjs';

const {values}=parseArgs({options:{input:{type:'string'},out:{type:'string'},tasks:{type:'string'}}});
const input=resolve(values.input??'maintenance/20261201-v05-root-cause');
const out=resolve(values.out??'verification/loop-replay-20261201');
await mkdir(out); // Exclusive run identity; do not overwrite earlier evidence.
const raw=await readFile(join(input,'deep-new.json'));
const history=JSON.parse(raw);if(history.errors.length)throw new Error('History has parse errors');
const inputs=JSON.parse(await readFile(join(input,'replay-inputs.json'),'utf8'));
const cohort=JSON.parse(await readFile(join(input,'cohort.json'),'utf8')).rows;
const focus=new Set(['portfolio-optimization','regex-chess','dna-assembly','tune-mjcf','largest-eigenval','model-extraction-relu-logits']);
const model={provider:'taotoken',model:'deepseek-flash',contextWindow:128000,maxTokens:16384,temperature:0,thinking:false};
const textOf=c=>(c??[]).filter(b=>b.type==='text').map(b=>b.text).join('\n');
const clone=value=>JSON.parse(JSON.stringify(value));
const envelope=o=>clone(Object.fromEntries(['provider','model','system','messages','tools','maxTokens','temperature','reasoningEffort'].filter(k=>o[k]!==undefined).map(k=>[k,o[k]])));

class RecordedAdapter extends LlmAdapter{
  constructor(trace,original,cutIndex,onSnapshot){super();Object.assign(this,{trace,original,cutIndex,onSnapshot,index:0,auxReplies:0,summaryFixtures:0});this.roleQueues={};
    for(const r of original.roles)(this.roleQueues[r.role]??=[]).push(r.text);
  }
  async resolveModel(provider,model){return {...await super.resolveModel(provider,model),context:{contextWindow:128000},inputModalities:['text'],reasoning:{efforts:[{id:'off',name:'Off'}]}};}
  async *stream(options){
    let block,finish='stop';
    if(options.purpose==='compaction'){
      this.summaryFixtures++;
      // Exercise the production failure shape, without purchasing a summary.
      block={type:'text',text:'Offline fixture: the recorded summary was truncated.'};finish='max-tokens';
    }else{
      let p;try{p=JSON.parse(textOf(options.messages[0]?.content));}catch{}
      if(p?.rolePolicy&&p?.contract){
        const role=p.contract.startsWith('Return {route:')?'planner':p.contract.startsWith('Return {replan:')?'monitor':'critic';
        block={type:'text',text:this.roleQueues[role]?.shift()??'{"replay_role_reply_unavailable":true}'};this.auxReplies++;
      }else{
        if(this.index===this.cutIndex&&this.onSnapshot){await this.onSnapshot(envelope(options));this.onSnapshot=null;}
        const s=this.trace.steps[this.index++];
        if(!s)block={type:'text',text:'END_OF_ARCHIVED_OBSERVATIONS: no new task execution or correctness claim.'};
        else{
          this.current=s;
          const note=this.original.notes[s.id];
          if(note){yield {type:'block-start',index:0,blockType:'text'};yield {type:'block-end',index:0,block:{type:'text',text:note}};}
          block={type:'tool-call',id:s.id,name:s.tool,arguments:JSON.stringify(s.args)};finish='tool-calls';
          const index=note?1:0;
          yield {type:'block-start',index,blockType:block.type};yield {type:'block-end',index,block};
          yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};yield {type:'finish',reason:{kind:finish}};return;
        }
      }
    }
    yield {type:'block-start',index:0,blockType:block.type};yield {type:'block-end',index:0,block};
    // These are adapter fixtures, not invented provider measurements.
    yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};yield {type:'finish',reason:{kind:finish}};
  }
}

function dominant(trace){
  const counts=new Map();for(const s of trace.steps){const key=probeKey(s.tool,s.args);counts.set(key,(counts.get(key)??0)+1);}
  const [key,count]=[...counts].sort((a,b)=>b[1]-a[1])[0];
  const indices=trace.steps.flatMap((s,i)=>probeKey(s.tool,s.args)===key?[i]:[]);
  // A common decision boundary after a sustained, already established loop.
  const occurrence=Math.min(38,count);return {key,count,occurrence,cutIndex:indices[occurrence-1]+1};
}

async function replay(trace,original,task,mode,{stopAtCut=false}={}){
  const d=join(out,task,mode);await mkdir(d,{recursive:true});
  const dom=dominant(trace);const actual=stopAtCut?{...trace,steps:trace.steps.slice(0,dom.cutIndex)}:trace;
  let snapshot,controller,executed=0,archivedReads=0;
  const adapter=new RecordedAdapter(actual,original,dom.cutIndex,async options=>{
    snapshot={task,mode,cutIndex:dom.cutIndex,dominant:dom,source:trace.source,sourceSha256:trace.session_sha256,request:options};
    await writeFile(join(d,'request-at-loop.json'),JSON.stringify(snapshot));
  });
  const ctx=await createKernel({directory:d,cwd:d,model,adapter,tools:false,runtimeFacts:original.runtimeFacts??[]});
  const ledger=new UsageLedger({maxRequests:null});
  // Observation ingestion has no environmental execution. Count all receipts,
  // including old budget/schema failures; do not truncate a historical stream.
  ledger.reserveTool=()=>++ledger.tools;
  const sessionId='replay-'+randomUUID();const abort=new AbortController();
  const recoveries=[];const recover=ctx.compaction.recoverStall.bind(ctx.compaction);
  ctx.compaction.recoverStall=async(agent,checkpoint,signal)=>{
    const before=ctx.tokenMeter.measure(agent.session);const beforeChars=JSON.stringify(agent.session.deriveMessages()).length;
    const r={atReceipt:executed+archivedReads,probe:checkpoint.probe,repeats:checkpoint.repeats,beforeEstimatedTokens:before.totalTokens,beforeChars};
    try{
      const result=await recover(agent,checkpoint,signal);const messages=agent.session.deriveMessages();
      Object.assign(r,{committed:result!==null,afterEstimatedTokens:ctx.tokenMeter.measure(agent.session).totalTokens,afterChars:JSON.stringify(messages).length,
        originalTaskPresent:messages.some(m=>textOf(m.content).includes(original.originalTask))});return result;
    }catch(e){r.error=e.message;throw e;}finally{recoveries.push(r);}
  };
  const plugin=apply(ctx,{sessionId,task:original.originalTask,directory:d,model,ledger,signal:abort.signal,
    controllerFactory:options=>{
      controller=new Controller(options);
      const observe=controller.observe.bind(controller);
      controller.observe=info=>observe({...info,isError:adapter.current.isError,exitCode:adapter.current.exitCode,timedOut:adapter.current.timedOut});
      if(mode==='recovery-disabled')controller.takeRecovery=()=>null;
      // End only the prerecorded stream. Do not call the fixture a solved task.
      controller.beforeFinish=async()=>null;
      controller.readEvidence=async()=>{
        const s=adapter.current;if(s?.tool!=='thld_evidence')throw new Error('Archived evidence stream misaligned');
        archivedReads++;controller.observationCount++;
        controller.readbacks.push({id:s.args.id,context:s.text});if(controller.readbacks.length>3)controller.readbacks.shift();
        await controller.log({type:'archived_evidence_read',sourceCallId:s.id});return s.text;
      };
      return controller;
    }});
  for(const schema of original.tools){
    if(schema.name==='thld_evidence')continue;
    ctx.tools.register({...schema,output:{schema:{type:'object'},render:(_,value)=>[{type:'text',text:value.text}]},execute:async args=>{
      const s=adapter.current;
      if(!s||s.tool!==schema.name||!isDeepStrictEqual(args,s.args))throw new Error('Archive dispatch identity mismatch');
      executed++;return {text:s.text,exitCode:s.exitCode,timedOut:s.timedOut,isError:s.isError};
    }});
  }
  let handle;
  try{
    handle=await ctx.agents.create({sessionId,meta:{cwd:d},agentOptions:{provider:model.provider,model:model.model,maxTokens:16384}});
    handle.agent.followup(createUserMessage({content:[{type:'text',text:original.originalTask}],source:{kind:'user'}}));
    await handle.agent.whenIdle();await ctx.sessions.flush(handle.agent.session);await plugin.flush();
    const error=plugin.error();if(error)throw new Error(JSON.stringify(error));
    const result={task,mode,scope:'Fixed playback; tools are archived receipt functions; no provider or environment execution.',
      source:trace.source,sourceSha256:trace.session_sha256,originalReceipts:actual.steps.length,adapterIssued:adapter.index-1,
      archivedBodies:executed,archivedReads,controllerObservations:controller.observationCount,roleReplies:adapter.auxReplies,
      fixtureSummaryRequests:adapter.summaryFixtures,recoveries,paidModelCalls:0,environmentExecutions:0,officialSuccess:null,
      nativeEvents:handle.agent.session.events?.length,dominant:dom,snapshotWritten:!!snapshot};
    await writeFile(join(d,'summary.json'),JSON.stringify(result,null,2));return result;
  }finally{await handle?.dispose();await plugin.flush();await ctx.fiber.dispose();}
}

const selected=values.tasks?new Set(values.tasks.split(',')):null;const rows=[];
for(const trace of history.trajectories){
  const task=trace.source.split('/jobs/thld-')[1].split('/')[0];if(selected&&!selected.has(task))continue;
  const original=inputs.find(r=>r.task===task);if(!original||original.session_sha256!==trace.session_sha256)throw new Error('Source identity mismatch '+task);
  const fixed=await replay(trace,original,task,'recovery-enabled');rows.push(fixed);
  console.log(JSON.stringify({task,receipts:fixed.originalReceipts,bodyReads:fixed.archivedBodies+fixed.archivedReads,recoveries:fixed.recoveries.length,committed:fixed.recoveries.filter(r=>r.committed).length,errors:fixed.recoveries.filter(r=>r.error).length}));
  if(focus.has(task))rows.push(await replay(trace,original,task,'recovery-disabled',{stopAtCut:true}));
  await writeFile(join(out,'progress.json'),JSON.stringify({finished:rows.map(r=>[r.task,r.mode]),originalTrajectories:history.trajectories.length}));
}
const fixed=rows.filter(r=>r.mode==='recovery-enabled');
const result={scope:'Full recorded-observation replay plus paired context snapshots. No counterfactual success or actual Token savings inferred.',
  generatedAt:new Date().toISOString(),historySha256:createHash('sha256').update(raw).digest('hex'),
  sourceHashes:Object.fromEntries(await Promise.all(['src/core.mjs','src/dsh.mjs','src/filter.mjs','src/policy.mjs', 'scripts/replay-loops.mjs'].map(async path=>[path,createHash('sha256').update(await readFile(new URL('../'+path,import.meta.url))).digest('hex')]))),
  trajectories:fixed.length,receipts:fixed.reduce((n,r)=>n+r.originalReceipts,0),archivedBodies:fixed.reduce((n,r)=>n+r.archivedBodies+r.archivedReads,0),
  recoveries:fixed.reduce((n,r)=>n+r.recoveries.length,0),committed:fixed.reduce((n,r)=>n+r.recoveries.filter(x=>x.committed).length,0),
  paidModelCalls:0,environmentExecutions:0,rows};
await writeFile(join(out,'report.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({...result,rows:undefined}));
