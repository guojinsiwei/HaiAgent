import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {main,root,prepareConfig} from '../cli.mjs';

test('CLI exports active-at-start config, pinned evaluations, and opt-in learning without overwriting files',()=>{
  const dir=fs.mkdtempSync(path.join(root,'.test-tmp','cli-')),registry=path.join(dir,'registry');
  const run=(...args)=>{let result;const log=console.log;console.log=s=>{result=JSON.parse(s);};
    try{main(args);return result;}finally{console.log=log;}};
  const state=run('init','--registry',registry),version=state.versions[state.active];
  const base=path.join(dir,'base.json'),out=path.join(dir,'new.json');
  fs.writeFileSync(base,JSON.stringify({structured_context:true,adaptive_recovery:true,role_model:'unchanged',
    harness_evolution:{mode:'old'},context_evolution:{mode:'old'},max_steps:60}));
  run('prepare','--registry',registry,'--base-config',base,'--out',out,'--learn','yes');
  const cfg=JSON.parse(fs.readFileSync(out));
  assert.equal(cfg.role_model,'unchanged');assert.equal(cfg.max_steps,60);
  assert.equal(cfg.collaboration_registry.directory,registry);assert.equal(cfg.collaboration_registry.mode,'shadow');
  assert.equal(cfg.collaboration_learning.enabled,true);assert.equal(cfg.harness_evolution,undefined);
  assert.equal(cfg.context_evolution,undefined);assert.equal(cfg.collaboration_evolution,undefined);
  const current=run('runtime-config','--registry',registry,'--mode','enforce');
  assert.equal(current.config.version_id,version.policy_id);assert.deepEqual(current.config.experiences,[]);
  assert.equal(current.registry_version_id,state.active);
  assert.throws(()=>run('prepare','--registry',registry,'--base-config',base,'--out',out),/EEXIST/);
  assert.throws(()=>run('prepare','--registry',registry,'--base-config',base,'--out',out,'--version',state.active),/evaluation/);
  assert.throws(()=>run('prepare','--registry',registry,'--base-config',base,'--out',out,'--evaluation','yes','--learn','yes'),/cannot also train/);
  const evaluation=prepareConfig(cfg,version,{registry,mode:'enforce',evaluation:true,runtime_sha256:state.runtime_sha256});
  assert.equal(evaluation.collaboration_evolution.mode,'enforce');assert.equal(evaluation.collaboration_registry,undefined);
  assert.equal(evaluation.collaboration_learning,undefined);
  assert.equal(prepareConfig({...cfg,max_output_tokens:1024},version,{registry,learn:true,runtime_sha256:state.runtime_sha256})
    .collaboration_learning.max_output_tokens,1024);
  const disabled=prepareConfig(cfg,version,{registry,mode:'off'});
  assert.equal(disabled.collaboration_learning,undefined);assert.equal(disabled.collaboration_registry,undefined);
  assert.throws(()=>run('status','--registry',registry,'--unexpected','yes'),/unknown/);
});
