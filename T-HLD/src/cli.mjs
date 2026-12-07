#!/usr/bin/env node
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { defaultPolicy, policyId } from './policy.mjs';
import { runConfigured, runCampaign } from './campaign.mjs';

const {version}=JSON.parse(await readFile(new URL('../package.json',import.meta.url),'utf8'));
const help = `T-HLD ${version} — correctness-first terminal reasoning on DSH
  t-hld check
  t-hld policy [--out policy.json]
  t-hld run --config run.json --baseline
  t-hld run --config run.json --policy learning/selected.json
  t-hld evolve --driver ./driver.mjs --out ./runs/learning
  t-hld campaign --driver ./driver.mjs --out ./runs/campaign

run.json requires task, cwd, directory, model and optional finite limits.
Baseline execution is explicit. Published policies are validated and recorded.
Learning drivers supply metered proposal/evaluation callbacks and official grades.
No model credentials are bundled.`;

async function main() {
  const {values,positionals}=parseArgs({allowPositionals:true,options:{
    help:{type:'boolean',short:'h'},config:{type:'string'},policy:{type:'string'},
    baseline:{type:'boolean'},driver:{type:'string'},out:{type:'string'}}});
  const command=positionals[0];
  if(values.help||!command){console.log(help);return;}
  if(positionals.length!==1)throw new Error('Unexpected positional arguments');
  if(command==='check'){
    const {UsageLedger}=await import('./dsh.mjs');
    const ledger=new UsageLedger();
    console.log(JSON.stringify({name:'T-HLD',version,dsh:'0.2.0-rc.2',
      policyId:policyId(defaultPolicy()),limits:ledger.limits,modelCalls:0},null,2));
  }else if(command==='policy'){
    const text=JSON.stringify(defaultPolicy(),null,2)+'\n';
    if(values.out)await writeFile(resolve(values.out),text,{flag:'wx'});else console.log(text);
  }else if(command==='run'){
    if(!values.config)throw new Error('--config required');
    const config=JSON.parse(await readFile(resolve(values.config),'utf8'));
    if(!config.directory||!config.cwd)throw new Error('Explicit cwd and fresh directory required');
    const result=await runConfigured(config,{policyPath:values.policy,baseline:values.baseline});
    console.log(JSON.stringify(result,null,2));
    if(result.status!=='submitted')process.exitCode=1;
  }else if(command==='evolve'||command==='campaign'){
    if(!values.driver||!values.out)throw new Error('--driver and --out required');
    const driver=await import(pathToFileURL(resolve(values.driver)).href);
    const factory=driver.createLearningOptions??driver.default;
    if(typeof factory!=='function')throw new Error('Driver must export createLearningOptions(out)');
    const options={...await factory(resolve(values.out)),out:resolve(values.out)};
    const result=command==='campaign'?await runCampaign(options):await (await import('./evolution.mjs')).evolve(options);
    console.log(JSON.stringify(result,null,2));
  }else throw new Error('Unknown command: '+command);
}
main().catch(error=>{console.error(error.stack??error.message);process.exitCode=1;});

