import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {main,root} from '../cli.mjs';

test('CLI initializes, exports pinned new-run config, advances synthetic feedback without activating, and refuses overwrite/source drift',()=>{
 fs.mkdirSync(path.join(root,'.test-tmp'),{recursive:true});
 const dir=fs.mkdtempSync(path.join(root,'.test-tmp','cli-'));
 const registry=path.join(dir,'registry'),original=console.log;
 const run=(...args)=>{let result;console.log=s=>{result=JSON.parse(s);};try{main(args);return result;}finally{console.log=original;}};
 const state=run('init','--registry',registry);
 const base=path.join(dir,'base.json'),out=path.join(dir,'new.json'),snapshot=path.join(dir,'snapshot.json');
 fs.writeFileSync(base,JSON.stringify({structured_context:true,adaptive_recovery:true,model:'same'}));
 run('prepare','--registry',registry,'--base-config',base,'--out',out);
 const cfg=JSON.parse(fs.readFileSync(out));
 assert.equal(cfg.model,'same');assert.equal(cfg.harness_evolution.policy_id,state.versions[state.active].policy_id);
 fs.writeFileSync(snapshot,JSON.stringify({taskId:'synthetic-cli-task',harnessEvolution:cfg.harness_evolution,events:[]}));
 const result=run('advance','--registry',registry,'--snapshot',snapshot,'--provenance','synthetic');
 assert.deepEqual(result.candidates,[]);assert.equal(result.activated,null);assert.equal(result.active,state.active);
 assert.equal(run('advance','--registry',registry,'--snapshot',snapshot,'--provenance','synthetic').feedback.duplicate,true);
 assert.throws(()=>run('prepare','--registry',registry,'--base-config',base,'--out',out),/EEXIST/);
 assert.throws(()=>run('status','--registry',registry,'--unexpected','yes'),/unknown/);
 const file=path.join(registry,'registry.json'),changed=JSON.parse(fs.readFileSync(file));
 changed.runtime_sha256='f'.repeat(64);fs.writeFileSync(file,JSON.stringify(changed));
 assert.throws(()=>run('propose','--registry',registry),/source changed/);
});
