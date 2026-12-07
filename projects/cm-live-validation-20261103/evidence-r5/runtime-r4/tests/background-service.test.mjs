import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {sourceLock} from '../lib/source-lock.mjs';
import {startBackground,stopBackground,backgroundStatus} from '../lib/background-service.mjs';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
test('actual hidden daemon starts, reports readiness, deduplicates starts and cooperatively stops without candidates',async()=>{
  const dir=fs.mkdtempSync(path.join(root,'.test-tmp','daemon-'));
  const suite=path.join(dir,'suite.json'),fixture=path.join(dir,'fixture');fs.mkdirSync(fixture);
  fs.writeFileSync(path.join(fixture,'controller.json'),'{}');
  const configFile=path.join(dir,'model.json'),taskFile=path.join(dir,'task.json');
  fs.writeFileSync(configFile,'{}');fs.writeFileSync(taskFile,'{"id":"heldout-task"}');
  fs.writeFileSync(suite,JSON.stringify({schema_version:1,
    local_cases:[{case_id:'normal',task_id:'heldout-normal',kind:'normal',fixture_dir:fixture,role:'monitor',expect:{checks:[{path:'answer.verdict',equals:'uncertain'}]}},
      {case_id:'failure',task_id:'heldout-failure',kind:'failure',fixture_dir:fixture,role:'monitor',expect:{checks:[{path:'answer.verdict',equals:'uncertain'}]}}],
    task_cases:[{case_id:'task',task_id:'heldout-task',task_file:taskFile,config_file:configFile,environment:{},interaction_authorized:true}]}));
  const registry=path.join(dir,'registry');new ExperienceStore(registry).init(sourceLock(root).sha256);
  const config=path.join(dir,'background.json');
  fs.writeFileSync(config,JSON.stringify({schema_version:1,registry,workspace:path.join(dir,'work'),python:'python',node:process.execPath,suite,
    budget_cny:2,per_case_budget_cny:1,max_jobs:1,poll_seconds:1,case_timeout_seconds:60,cost_ratio_limit:1.05,allow_live:false}));
  try{
    const start=await startBackground(config);assert.equal(start.started,true);assert.equal(start.running,true);
    assert.equal((await startBackground(config)).already_running,true);
    assert.equal(stopBackground(config).stop_requested,true);
    for(let n=0;n<100&&backgroundStatus(config).running;n++)await sleep(100);
    assert.equal(backgroundStatus(config).running,false);
    assert.equal(new ExperienceStore(registry).read().history.length,1);
  }finally{
    stopBackground(config);
    for(let n=0;n<100&&backgroundStatus(config).running;n++)await sleep(100);
    assert.equal(backgroundStatus(config).running,false,'test daemon must stop');
  }
});
