import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {PolicyRegistry} from './lib/registry.mjs';
import {summarizeSnapshot} from './lib/feedback.mjs';
import {sourceLock} from './lib/source-lock.mjs';
import {validateHarnessConfig} from './yz_source/src/harness-policy.mjs';

export const root=path.dirname(fileURLToPath(import.meta.url));
export function prepareConfig(base,version,mode='shadow') {
  if(!['off','shadow','enforce'].includes(mode))throw Error('mode must be off, shadow, or enforce');
  const result=structuredClone(base);
  for(const key of ['context_evolution','context_evolution_source_sha256','evolution_policy','evolution_mode',
    'capture_evolution_cuts','evolution_source_sha256','harness_evolution','harness_evolution_source_sha256'])delete result[key];
  if(mode!=='off') {
    if(result.structured_context!==true||result.adaptive_recovery!==true)throw Error('enable structured_context and adaptive_recovery in the base configuration');
    result.harness_evolution=validateHarnessConfig({schema_version:1,mode,policy:version.policy,policy_id:version.policy_id});
    result.harness_evolution_source_sha256=sourceLock(root).sha256;
  }
  return result;
}
const help=`YZ Harness policy evolution (new runs only)
  init --registry DIR
  ingest --registry DIR --snapshot controller.json --provenance production_snapshot|synthetic
  propose --registry DIR
  advance --registry DIR --snapshot controller.json --provenance production_snapshot|synthetic [--report FILE]
  prepare --registry DIR --base-config FILE --out NEW_FILE [--mode shadow|enforce|off]
          [--version ID --evaluation yes]  (candidate validation only)
  evaluate --registry DIR --report FILE
  promote --registry DIR --report-id ID
  rollback --registry DIR --version ID
  status --registry DIR
  lock
No command sends model requests or performs GUI actions. Promotion requires recorded real-model
local and task-level validation. Candidate evaluation configuration does not activate a policy.`;
export function main(argv) {
  const [command,...args]=argv;
  if(!command||command==='help'){console.log(help);return;}
  const options={};
  for(let i=0;i<args.length;i+=2) {
    if(!args[i].startsWith('--')||args[i+1]===undefined||args[i+1].startsWith('--')||options[args[i].slice(2)]!==undefined)throw Error('invalid or duplicate argument');
    options[args[i].slice(2)]=args[i+1];
  }
  const allowed={init:['registry'],ingest:['registry','snapshot','provenance'],propose:['registry'],
    prepare:['registry','base-config','out','mode','version','evaluation'],evaluate:['registry','report'],
    promote:['registry','report-id'],rollback:['registry','version'],status:['registry'],lock:[],
    advance:['registry','snapshot','provenance','report']};
  if(!allowed[command]||Object.keys(options).some(k=>!allowed[command].includes(k)))throw Error('unknown command/argument');
  const need=k=>{if(!options[k])throw Error(`missing --${k}`);return options[k];};
  if(command==='lock'){console.log(JSON.stringify(sourceLock(root),null,2));return;}
  const registry=new PolicyRegistry(path.resolve(need('registry')));
  let result;
  if(command==='init')result=registry.init(sourceLock(root).sha256);
  else if(command==='status')result=registry.read();
  else {
    const state=registry.read();
    if(state.runtime_sha256!==sourceLock(root).sha256)throw Error('source changed since registry initialization; create a new registry and revalidate');
    if(command==='ingest')result=registry.ingest(summarizeSnapshot(fs.readFileSync(need('snapshot')),need('provenance')));
    else if(command==='advance') {
      const feedback=registry.ingest(summarizeSnapshot(fs.readFileSync(need('snapshot')),need('provenance')));
      const candidates=registry.propose();
      let evaluation=null,activated=null;
      if(options.report) {
        evaluation=registry.evaluate(JSON.parse(fs.readFileSync(options.report,'utf8')));
        if(evaluation.eligible)activated=registry.promote(evaluation.id);
      }
      result={feedback,candidates,evaluation,activated,active:registry.read().active};
    }
    else if(command==='propose')result=registry.propose();
    else if(command==='evaluate')result=registry.evaluate(JSON.parse(fs.readFileSync(need('report'),'utf8')));
    else if(command==='promote')result=registry.promote(need('report-id'));
    else if(command==='rollback')result=registry.rollback(need('version'));
    else if(command==='prepare') {
      const id=options.version??state.active;
      const version=Array.isArray(state.versions)?state.versions.find(v=>v.id===id):state.versions[id];
      if(!version)throw Error('unknown policy version');
      if(id!==state.active&&options.evaluation!=='yes')throw Error('non-active version requires --evaluation yes');
      if(options.evaluation&&options.evaluation!=='yes')throw Error('evaluation flag must be yes');
      const config=prepareConfig(JSON.parse(fs.readFileSync(need('base-config'),'utf8')),version,options.mode??'shadow');
      fs.writeFileSync(need('out'),JSON.stringify(config,null,2)+'\n',{flag:'wx'});
      result={written:path.resolve(options.out),version:id,mode:options.mode??'shadow',evaluation:id!==state.active};
    }
  }
  console.log(JSON.stringify(result,null,2));
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  try{main(process.argv.slice(2));}catch(error){console.error(error.message);process.exitCode=1;}
}
