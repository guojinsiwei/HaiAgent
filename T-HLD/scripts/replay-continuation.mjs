/** Paired first-decision continuations at archived loop checkpoints.
 * The model sees real recorded observations. No returned tool is executed.
 * A new action is a proposal, never a solved task or measured environment gain.
 */
import {readFile,writeFile,appendFile,mkdir,readdir} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {parseArgs} from 'node:util';
const {values}=parseArgs({options:{input:{type:'string'},out:{type:'string'},runtime:{type:'string'},'budget-microcny':{type:'string'}}});
const input=resolve(values.input),out=resolve(values.out),runtime=resolve(values.runtime??resolve(import.meta.dirname,'..'));
await mkdir(out); // Fresh analysis only: never replay a prior uncertain request.
const {createKernel,UsageLedger}=await import(pathToFileURL(join(runtime,'src/dsh.mjs')).href);
const {probeKey,actionKey}=await import(pathToFileURL(join(runtime,'src/core.mjs')).href);
let supplied='';for await(const b of process.stdin)supplied+=b;
const key=JSON.parse(supplied).key;supplied='';if(!key)throw new Error('Missing key');process.env.THLD_REPLAY_KEY=key;
const sanitize=e=>String(e?.message??e).replaceAll(key,'[redacted]');
const model={provider:'taotoken',model:'deepseek-flash',api:'anthropic-messages',baseURL:'https://api.taotoken.net/token',apiKeyEnv:'THLD_REPLAY_KEY',contextWindow:128000,maxTokens:16384,temperature:0,thinking:false,reasoningEfforts:{off:'off',high:'high'}};
const ledger=new UsageLedger({maxTools:600,maxTokens:null,maxOutputTokens:16384,auxiliaryMaxOutputTokens:16384,requestTimeoutMs:180000,timeoutMs:7200000,maxCostMicroCny:Number(values['budget-microcny']??8000000),inputCeilingTokens:128000});
const ctx=await createKernel({directory:out,cwd:out,model,tools:false});
const rows=[];let blocked=false;
const tasks=(await readdir(input,{withFileTypes:true})).filter(x=>x.isDirectory()).map(x=>x.name).sort();
const append=row=>appendFile(join(out,'requests.jsonl'),JSON.stringify(row)+'\n',{flush:true});
try{
  let pairIndex=0;
  for(const task of tasks){
    const files=['recovery-enabled','recovery-disabled'].map(mode=>join(input,task,mode,'request-at-loop.json'));
    let pair;try{pair=await Promise.all(files.map(async p=>JSON.parse(await readFile(p,'utf8'))));}catch(e){if(e.code==='ENOENT')continue;throw e;}
    if(pair[0].cutIndex!==pair[1].cutIndex||pair[0].sourceSha256!==pair[1].sourceSha256)throw new Error('Unpaired source boundary');
    if(pairIndex++%2===1)pair.reverse();
    for(const point of pair){
      if(blocked)break;
      const request={...point.request,provider:model.provider,model:model.model,temperature:0,reasoningEffort:'off',maxTokens:16384,signal:AbortSignal.timeout(180000)};
      const requestText=JSON.stringify(point.request),requestSha256=createHash('sha256').update(requestText).digest('hex');
      let reservation,usage,finish;const blocks=[];let error;
      try{
        reservation=ledger.reserve(request,'replay-first-decision');
        await append({...reservation,event:'reserved',task,mode:point.mode,sourceSha256:point.sourceSha256,cutIndex:point.cutIndex,requestSha256});
        for await(const chunk of ctx.llm.stream(request)){
          if(chunk.type==='usage')usage=chunk.usage;
          if(chunk.type==='finish'){finish=chunk.reason.kind;if(chunk.reason.error)error=chunk.reason.error;}
          if(chunk.type==='block-end')blocks.push(chunk.block);
        }
      }catch(e){error=sanitize(e);}
      finally{
        if(reservation){ledger.settle(reservation,usage,finish);await append({...reservation,event:'settled',task,mode:point.mode});}
      }
      const calls=blocks.filter(b=>b.type==='tool-call').map(b=>{
        let args;try{args=JSON.parse(b.arguments);}catch{args={unparsed:b.arguments};}
        return {tool:b.name,args,canonicalProbe:probeKey(b.name,args),exactAction:actionKey(b.name,args),sameProbe:probeKey(b.name,args)===point.dominant.key};
      });
      const row={task,mode:point.mode,cutIndex:point.cutIndex,sourceSha256:point.sourceSha256,requestSha256,requestBytes:Buffer.byteLength(requestText),
        finish,status:reservation?.status??'not_dispatched',tokens:reservation?.tokens??null,costMicroCny:reservation?.costMicroCny??null,
        usage,error:error?sanitize(error):undefined,calls,assistantText:blocks.filter(b=>b.type==='text').map(b=>b.text).join('\n'),
        repeatedDominantProbe:calls.some(c=>c.sameProbe),proposedDifferentAction:calls.length>0&&calls.every(c=>!c.sameProbe),
        environmentExecutions:0,officialSuccess:null};
      rows.push(row);await writeFile(join(out,'decisions.json'),JSON.stringify(rows,null,2));
      console.log(JSON.stringify({task,mode:point.mode,status:row.status,finish,tokens:row.tokens,costMicroCny:row.costMicroCny,
        repeatedDominantProbe:row.repeatedDominantProbe,calls:calls.map(c=>({tool:c.tool,sameProbe:c.sameProbe,command:String(c.args.command??c.args.file_path??'').slice(0,240)}))}));
      if(error||reservation?.status!=='settled'||!['tool-calls','stop'].includes(finish))blocked=true;
    }
    if(blocked)break;
  }
}finally{await ctx.fiber.dispose();}
const result={scope:'Paired first proposed decision only. Historical outputs are read-only. No new command execution, official scoring, full-task success or end-to-end Token improvement.',
  model:{...model,apiKeyEnv:'THLD_REPLAY_KEY'},limits:ledger.limits,paidRequests:ledger.records.length,blocked,
  unknown:ledger.summary().unknown,accountedTokens:ledger.total,accountedMicroCny:ledger.cost,environmentExecutions:0,
  originalQueuesResumed:false,rows};
await writeFile(join(out,'report.json'),JSON.stringify(result,null,2));
console.log(JSON.stringify({...result,model:undefined,limits:undefined,rows:undefined}));
if(blocked)process.exitCode=2;
