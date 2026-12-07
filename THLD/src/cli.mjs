#!/usr/bin/env node
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { defaultPolicy, validatePolicy, policyId } from './policy.mjs';

const help = `THLD 0.1 — DSH terminal reasoning with evidence filtering
  thld check
  thld policy [--out policy.json]
  thld run --config run.json [--policy selected.json]
  thld evolve --driver ./experiment.mjs --out ./runs/learning

run.json: {task,cwd,directory,model:{provider,model,baseURL,apiKeyEnv},limits}
Policy accepts either a policy object or an evolution publication containing policy.
Paths in run.json resolve from the invoking directory. Use a fresh result directory.
The evolution driver is trusted local JavaScript exporting createLearningOptions(out).
It supplies training receipts, validation tasks, a metered proposer and official evaluator.`;

async function main() {
  const { values, positionals } = parseArgs({allowPositionals:true,options:{
    help:{type:'boolean',short:'h'},config:{type:'string'},policy:{type:'string'},driver:{type:'string'},out:{type:'string'}
  }});
  const command=positionals[0];
  if(values.help || !command) { console.log(help);return; }
  if(positionals.length!==1) throw new Error('Unexpected positional arguments');
  if(command==='policy') {
    const text=JSON.stringify(defaultPolicy(),null,2)+'\n';
    if(values.out) await writeFile(resolve(values.out),text,{flag:'wx'});else console.log(text);
  } else if(command==='check') {
    if(Number(process.versions.node.split('.')[0])<24) throw new Error('Node >=24 required');
    const { UsageLedger } = await import('./dsh.mjs');
    new UsageLedger();
    console.log(JSON.stringify({name:'THLD',version:'0.1.0',dsh:'0.2.0-rc.2',policyId:policyId(defaultPolicy()),dependencies:'imported',modelCalls:0},null,2));
  } else if(command==='run') {
    if(!values.config) throw new Error('--config is required');
    const config=JSON.parse(await readFile(resolve(values.config),'utf8'));
    let policy=defaultPolicy();
    if(values.policy) {const data=JSON.parse(await readFile(resolve(values.policy),'utf8'));policy=validatePolicy(data.policy??data);}
    if(!config.directory || !config.cwd) throw new Error('config requires explicit cwd and fresh directory');
    const { runTask }=await import('./dsh.mjs');
    const result=await runTask({...config,policy});
    console.log(JSON.stringify(result,null,2));
    if(result.status!=='completed') process.exitCode=1;
  } else if(command==='evolve') {
    if(!values.driver || !values.out) throw new Error('--driver and --out are required');
    const driver=await import(pathToFileURL(resolve(values.driver)).href);
    const factory=driver.createLearningOptions??driver.default;
    if(typeof factory!=='function') throw new Error('Driver must export createLearningOptions(out)');
    const { evolve }=await import('./evolution.mjs');
    const options=await factory(resolve(values.out));
    console.log(JSON.stringify(await evolve({...options,out:resolve(values.out)}),null,2));
  } else throw new Error(`Unknown command: ${command}`);
}
main().catch(error=>{console.error(error.stack??error.message);process.exitCode=1;});
