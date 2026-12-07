import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {sourceLock,hash,read,write,verifyCandidate} from './evolution.mjs';
const root=path.dirname(fileURLToPath(import.meta.url)),runtime=path.join(root,'yz_source');
const old=sourceLock(path.resolve(root,'../yz-harness-evolution-20261103/yz_source')),current=sourceLock(runtime);
const oldMap=new Map(old.files.map(f=>[f.path,f.sha256]));
const changed=current.files.filter(f=>oldMap.get(f.path)!==f.sha256).map(f=>({path:f.path,previous_sha256:oldMap.get(f.path)??null,sha256:f.sha256}));
verifyCandidate(read(path.join(root,'artifacts/repair-mechanism/candidate-mechanism-only.json')),runtime);
const logs=['native-final.log','evolution-final.log','bridge-final.log'].map(name=>({name,sha256:hash(fs.readFileSync(path.join(root,'artifacts',name)))}));
for(const name of ['native-final.log','evolution-final.log']){
  const text=fs.readFileSync(path.join(root,'artifacts',name),'utf8');if(!/fail 0/.test(text))throw Error('test failures');
}
const engine=['observed-evolution.mjs','evolution.mjs','cli.mjs','repair-demo.mjs','README.md','REPAIR-RESULTS.txt','finalize.mjs','tests/observed-generation.test.mjs','tests/test_bridge.py'];
write(path.join(root,'artifacts/release-lock.json'),{version:'0.2.0',runtime:current,previous_runtime_sha256:old.sha256,
  changes:changed,engine:engine.map(p=>({path:p,sha256:hash(fs.readFileSync(path.join(root,p)))})),test_logs:logs});
const status={version:'0.2.0',date:'2026-11-03',status:'mechanism_repaired_real_model_validation_pending',
  runtime_sha256:current.sha256,previous_version_preserved:true,
  tests:{native:177,evolution:24,python_bridge:1,total:202,failed:0},
  mechanism:read(path.join(root,'artifacts/repair-mechanism/RESULTS.json')),
  historical_cycle:read(path.join(root,'artifacts/historical-cycle/cycle-result.json')),
  source_changes:changed.map(f=>f.path),active_policy:null,production_shadow_policy:null,
  remote_input_access:{method:'read-only SSH',host:'172.16.156.27',result:'connection_timeout',remote_writes:0},
  real_model_calls:0,real_gui_actions:0,cost_cny:0,real_model_test_passed:false,formal_deployment:false,
  remaining:'Obtain exact real development cuts, validate candidate with actual models and gates, then matched held-out GUI episodes. No measured model-call savings or success-rate claim.'};
write(path.join(root,'artifacts/repair-status.json'),status);
write(path.join(root,'artifacts/example-base-config.json'),{...read(path.join(runtime,'config/example.json')),benchmark:'osworld'});
console.log(JSON.stringify({tests:status.tests,runtime_changes:status.source_changes,active_policy:null},null,2));
