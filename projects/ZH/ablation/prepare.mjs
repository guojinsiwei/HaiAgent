// Frozen held-out ablations. Preparation never calls a model or publishes a version.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {validateCollaborationConfig,configId} from '../yz_source/src/collaboration-experience.mjs';
import {sourceLock} from '../lib/source-lock.mjs';

export function makeArms(base, learned, initial) {
  learned=validateCollaborationConfig(learned);initial=validateCollaborationConfig(initial);
  if(!learned||!initial||[learned,initial].some(c=>c.workflow?.hook!=='agent_main'))throw Error('Two pinned main-workflow configs required');
  if(learned.experiences.some(e=>!['task','collaboration'].includes(e.kind)))throw Error('Classify legacy experience before ablation');
  if(initial.experiences.length||initial.execution_policy)throw Error('Initial config must precede cross-task learning');
  const arms={};
  for(const name of ['full','without_local','without_task','without_collaboration']) {
    const c=structuredClone(learned);
    if(name==='without_task')c.experiences=c.experiences.filter(e=>e.kind!=='task');
    if(name==='without_collaboration') {
      c.experiences=c.experiences.filter(e=>e.kind!=='collaboration');
      c.workflow=structuredClone(initial.workflow);delete c.execution_policy;
    }
    c.mode='enforce';c.version_id=configId(c.experiences,c.execution_policy,c.workflow);
    const cfg=structuredClone(base);
    for(const k of ['api_key','provider_key_file','collaboration_registry','collaboration_learning','harness_evolution','context_evolution','shared_budget'])delete cfg[k];
    Object.assign(cfg,{allow_live:false,monetary_limits_disabled:false,task_memory_enabled:name!=='without_local',
      collaboration_evolution:c,solver_reasoning_effort:'low',role_reasoning_effort:'low',
      collaboration_learning:{enabled:false},api_key_env:'SUZ_API_KEY'});
    arms[name]=cfg;
  }
  return arms;
}

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  const [basePath,learnedPath,initialPath,out]=process.argv.slice(2);
  if(!out)throw Error('Usage: node ablation/prepare.mjs BASE.json LEARNED.json INITIAL.json NEW_DIRECTORY');
  const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
  const config=x=>x.config??x;
  const arms=makeArms(read(basePath),config(read(learnedPath)),config(read(initialPath)));
  fs.mkdirSync(out,{recursive:false});
  const lock=sourceLock(path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'));
  for(const [name,cfg] of Object.entries(arms)) {
    cfg.collaboration_source_sha256=lock.sha256;
    fs.writeFileSync(path.join(out,name+'.json'),JSON.stringify(cfg,null,2));
  }
  const a=arms.full.collaboration_evolution,b=arms.without_collaboration.collaboration_evolution;
  fs.writeFileSync(path.join(out,'plan.json'),JSON.stringify({schema_version:1,arms:Object.keys(arms),runtime_sha256:lock.sha256,
    mode:'frozen_heldout',learning_enabled:false,
    task_effect_available:a.experiences.some(e=>e.kind==='task'),
    collaboration_effect_available:JSON.stringify(a.workflow)!==JSON.stringify(b.workflow)||!!a.execution_policy,
    note:'No workflow/policy difference means collaboration benefit is not identifiable in this batch.'},null,2));
}
