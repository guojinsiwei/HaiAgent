/** Full historical observation replay: executes no recorded tool or model request. */
import {readFile,writeFile,mkdtemp,rm,mkdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {EvidenceStore} from '../src/filter.mjs';
import {Controller} from '../src/core.mjs';

const root=resolve(import.meta.dirname,'..');
const bytes=await readFile(join(root,'verification/history.json'));
const data=JSON.parse(bytes);
if(data.errors.length || data.trajectories.length!==51)throw new Error('Historical coverage mismatch');
const temp=await mkdtemp(join(tmpdir(),'t-hld-replay-'));
const rows=[];
const baselineIndex=process.argv.indexOf('--baseline-filter');
const Baseline=baselineIndex>=0?(await import(pathToFileURL(resolve(process.argv[baselineIndex+1])).href)).EvidenceStore:null;
try{
  for(let i=0;i<data.trajectories.length;i++){
    const trace=data.trajectories[i];
    const store=new EvidenceStore({directory:join(temp,String(i),'filter'),maxChars:3000});
    const baseline=Baseline?new Baseline({directory:join(temp,String(i),'baseline'),maxChars:6000}):null;
    const equal=Baseline?new Baseline({directory:join(temp,String(i),'baseline-equal'),maxChars:3000}):null;
    let raw=0,shown=0,duplicates=0,observations=0,baselineShown=0,equalShown=0;
    // Replay every observation for the filter even if the new controller would stop earlier.
    for(const s of trace.steps){
      const e=await store.capture({tool:s.tool,callId:s.id??'',text:s.text,exitCode:s.exitCode,timedOut:s.timedOut,isError:s.isError});
      raw+=s.text.length;shown+=e.context.length;duplicates+=Number(Boolean(e.duplicateOf));observations++;
      if(baseline){const old=await baseline.capture({tool:s.tool,callId:s.id??'',text:s.text,exitCode:s.exitCode,timedOut:s.timedOut,isError:s.isError});baselineShown+=old.context.length;}
      if(equal){const old=await equal.capture({tool:s.tool,callId:s.id??'',text:s.text,exitCode:s.exitCode,timedOut:s.timedOut,isError:s.isError});equalShown+=old.context.length;}
    }
    let c;let plans=0;let accepted=0;let rejected=0;let stop=null;
    c=new Controller({task:'Offline recorded-observation replay; do not infer an official score.',directory:join(temp,String(i),'controller'),
      complete:async ({role,prompt})=>{
        const input=JSON.parse(prompt), ids=[...c.context().shown];
        if(role==='monitor')return JSON.stringify({replan:true,reason:'Recorded replay requires a discriminating alternative.',progress:[]});
        if(role==='critic')return JSON.stringify({complete:false,reason:'Offline replay has no newly executed task verification.',evidence:[]});
        const mechanisms=['Inspect input schema.','Use a standard parser.','Replace the algorithm.','Check environment dependencies.'];
        const route=mechanisms[plans++%mechanisms.length];return JSON.stringify({route,checks:['Real task checks must pass.'],
          ...(input.currentRoute?{change:{dimension:'mechanism',before:input.currentRoute.route,after:route,reason:'Recorded stagnation evidence.',evidence:ids.slice(0,1)}}:{})});
      }});
    for(const s of trace.steps){
      try{
        await c.beforeStep();
        if(c.admit(s.tool,s.args)){rejected++;continue;}
        accepted++;await c.observe(s);
      }catch(error){if(error.code!=='THLD_STOP')throw error;stop={reason:error.reason,at:accepted+rejected};break;}
    }
    rows.push({sessionId:trace.session_id,source:trace.source,sessionSha256:trace.session_sha256,
      observations,rawChars:raw,shownChars:shown,baselineShownChars:baseline?baselineShown:null,equalBudgetBaselineChars:equal?equalShown:null,ratio:raw?shown/raw:null,duplicateReferences:duplicates,
      controller:{accepted,rejected,stop,roleCalls:c.status.roleCalls}});
  }
}finally{await rm(temp,{recursive:true,force:true});}
const raw=rows.reduce((n,r)=>n+r.rawChars,0),shown=rows.reduce((n,r)=>n+r.shownChars,0);
if(rows.some(r=>r.controller.stop||r.controller.rejected||r.controller.accepted!==r.observations))
  throw new Error('Advisory controller interrupted a recorded trajectory');
const result={scope:'Full observation filter replay plus scripted-role control replay. No tool execution, model call, official score or counterfactual Token saving.',
  sourceHashes:Object.fromEntries(await Promise.all(['core','filter','policy'].map(async name=>[name,createHash('sha256').update(await readFile(join(root,'src',name+'.mjs'))).digest('hex')]))),
  baseline:Baseline?{sourceSha256:createHash('sha256').update(await readFile(resolve(process.argv[baselineIndex+1]))).digest('hex'),previewChars:6000,equalPreviewChars:3000}:null,
  historySha256:createHash('sha256').update(bytes).digest('hex'),trajectories:rows.length,
  observations:rows.reduce((n,r)=>n+r.observations,0),rawChars:raw,shownChars:shown,ratio:shown/raw,
  baselineShownChars:Baseline?rows.reduce((n,r)=>n+r.baselineShownChars,0):null,
  equalBudgetBaselineChars:Baseline?rows.reduce((n,r)=>n+r.equalBudgetBaselineChars,0):null,
  controlledStops:rows.filter(r=>r.controller.stop).length,rows};
await mkdir(join(root,'verification'),{recursive:true});
await writeFile(join(root,'verification/replay.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({...result,rows:undefined},null,2));
