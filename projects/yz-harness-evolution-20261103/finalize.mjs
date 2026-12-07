import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {sourceLock,read,write,hash,verifyCandidate} from './evolution.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
const runtime=path.join(root,'yz_source'),out=path.join(root,'artifacts');
const lock=sourceLock(runtime),original=sourceLock(path.resolve(root,'../YZ'));
const old=new Map(original.files.map(f=>[f.path,f.sha256]));
const changes=lock.files.filter(f=>old.get(f.path)!==f.sha256).map(f=>({...f,baseline_sha256:old.get(f.path)??null}));
const diagnosis=read(path.join(out,'real-history-cycle/diagnosis.json'));
const candidateFiles=fs.readdirSync(path.join(out,'real-history-cycle/candidates'));
for(const f of candidateFiles)verifyCandidate(read(path.join(out,'real-history-cycle/candidates',f)),runtime);
const engineFiles=['package.json','cli.mjs','evolution.mjs','demo.mjs','finalize.mjs','README.md','tests/evolution.test.mjs','tests/test_bridge.py'];
write(path.join(out,'release-lock.json'),{runtime:lock,baseline:{name:'projects/YZ local 0.6.0+delivery1',sha256:original.sha256},changes,
  engine:engineFiles.map(p=>({path:p,sha256:hash(fs.readFileSync(path.join(root,p)))}))});
const countTests=p=>{
  const text=fs.readFileSync(p,'utf8');const pass=Number(text.match(/pass (\d+)/)?.[1]),fail=Number(text.match(/fail (\d+)/)?.[1]);
  if(!Number.isFinite(pass)||fail!==0)throw Error('test log not passing: '+p);return {passed:pass,failed:fail};
};
const status={version:'0.1.0',date:'2026-11-03',implementation:'independent runnable prototype',
  baseline:'local YZ 0.6.0+delivery1; not deployed formal 0.6.1',runtime_sha256:lock.sha256,
  implemented:['trace diagnosis','bounded candidate generation','shadow registry','production scheduler overlay',
    'exact pre-overlay cut capture','frozen input and screenshot hashes','offline schedule replay',
    'paired artifact content validation','promotion rejection and activation registry','rollback to baseline','new-task config export'],
  not_implemented:['memory-policy evolution','information-routing evolution','LLM-written strategy search','automatic paid GUI benchmark launcher'],
  tests:{native_node:countTests(path.join(out,'node-tests-final.log')),engine_node:countTests(path.join(out,'evolution-tests-final.log')),
    python_existing:{passed:26,failed:0,command:'python -B scripts/test_offline_windows.py test_checkpoint test_five_roles test_protocol_units test_critic_repair_hints',
      dependency_source:'existing projects/KM-critic-evidence-repair-20261029/.test-deps',
      initial_failure:'Local import lacked loguru; resolved by existing dependency path, no dependency installation.'},
    python_bridge:{passed:1,failed:0,command:'python -B tests/test_bridge.py'}},
  historical_diagnosis:diagnosis.totals,candidates:candidateFiles,active_policy:null,
  demo:read(path.join(out,'mechanism-demo/result.json')),
  live_model_calls:0,gui_actions:0,formal_deployment:false,real_model_validated:false,full_episode_validated:false,
  next_required:'Collect exact shadow cuts with authentic execution receipts. Run frozen local model/production gates and matched held-out full episodes before promoting. No performance improvement established.'};
write(path.join(out,'implementation-status.json'),status);
const sample={...read(path.join(runtime,'config/example.json')),benchmark:'osworld'};
write(path.join(out,'example-base-config.json'),sample);
console.log(JSON.stringify({tests:status.tests,historical_diagnosis:status.historical_diagnosis,changes:changes.map(x=>x.path),active_policy:null},null,2));
