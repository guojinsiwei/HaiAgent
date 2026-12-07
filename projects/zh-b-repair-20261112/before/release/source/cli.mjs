import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {ExperienceStore} from './lib/experience-store.mjs';
import {sourceLock} from './lib/source-lock.mjs';
import {experienceId,validateExperience,validateCollaborationConfig} from './yz_source/src/collaboration-experience.mjs';

export const root=path.dirname(fileURLToPath(import.meta.url));
export function runtimeConfig(version,mode='shadow') {
  return validateCollaborationConfig({schema_version:1,mode,version_id:version.policy_id,
    experiences:version.experiences.map(({sources,...record})=>validateExperience(record)),
    ...(version.execution_policy===undefined?{}:{execution_policy:version.execution_policy}),
    ...(version.workflow==null?{}:{workflow:version.workflow})});
}
export function normalizeProposal(proposal) {
  if(!proposal||!Array.isArray(proposal.experiences))throw Error('proposal experiences required');
  return {...proposal,experiences:proposal.experiences.map(({sources,id,...content})=>({
    ...validateExperience({...content,id:id??experienceId(content)}),sources}))};
}
export function prepareConfig(base,version,options) {
  const {registry,mode='shadow',evaluation=false,learn=false,runtime_sha256}=options;
  if(!['shadow','enforce','off'].includes(mode))throw Error('invalid mode');
  const result=structuredClone(base);
  for(const key of ['context_evolution','context_evolution_source_sha256','evolution_policy','evolution_mode',
    'capture_evolution_cuts','evolution_source_sha256','harness_evolution','harness_evolution_source_sha256',
    'collaboration_registry','collaboration_evolution','collaboration_learning','collaboration_source_sha256'])delete result[key];
  if(mode!=='off') {
    if(!result.structured_context||!result.adaptive_recovery)throw Error('structured_context and adaptive_recovery required');
    result.collaboration_source_sha256=runtime_sha256;
    if(evaluation)result.collaboration_evolution=runtimeConfig(version,mode);
    else result.collaboration_registry={directory:path.resolve(registry),mode};
    if(learn) {
      if(evaluation)throw Error('candidate evaluation cannot also train on held-out tasks');
      const max_output_tokens=Math.min(version.workflow?.hook==='agent_main'?32768:4096,result.max_output_tokens??4096);
      if(!Number.isSafeInteger(max_output_tokens)||max_output_tokens<256)throw Error('learning requires an output limit of at least 256 tokens');
      result.collaboration_learning={enabled:true,registry_dir:path.resolve(registry),max_input_chars:80000,max_output_tokens};
    }
  } else if(learn)throw Error('learning requires collaboration enabled');
  return result;
}
const help=`CM workflow evolution, typed cross-task experience and background evaluation
  init --registry DIR [--main-workflow yes]
  ingest --registry DIR --snapshot FILE --provenance production_snapshot|synthetic
  propose --registry DIR --proposal FILE
  rebase --registry DIR --candidate ID --lane task|workflow
  runtime-config --registry DIR [--mode shadow|enforce]
  learning-context --registry DIR
  prepare --registry DIR --base-config FILE --out NEW [--mode shadow|enforce|off] [--learn yes|no]
          [--version ID --evaluation yes]
  evaluate --registry DIR --report FILE
  promote --registry DIR --report-id ID
  rollback --registry DIR --version ID
  status --registry DIR
  lock
  background-init --settings SETTINGS.json --config NEW.json
  background-start --config FILE
  background-status --config FILE
  background-stop --config FILE
Active versions resolve once at task construction. Candidate evaluation stays pinned.
--learn yes enables a metered post-task analysis call; candidate publication requires independent validation.
background-start launches the configured evaluator; allow_live and the suite control real model/GUI execution.
Other management commands do not send model requests or perform GUI actions.`;
export function main(argv) {
  const [command,...args]=argv;
  if(!command||command==='help'){console.log(help);return;}
  const options={};
  for(let i=0;i<args.length;i+=2) {
    if(!args[i].startsWith('--')||args[i+1]===undefined||args[i+1].startsWith('--')||Object.hasOwn(options,args[i].slice(2)))throw Error('invalid or duplicate argument');
    options[args[i].slice(2)]=args[i+1];
  }
  const allowed={init:['registry','main-workflow'],ingest:['registry','snapshot','provenance'],propose:['registry','proposal'],
    rebase:['registry','candidate','lane'],
    'runtime-config':['registry','mode','learning-context'],'learning-context':['registry'],prepare:['registry','base-config','out','mode','learn','version','evaluation'],
    evaluate:['registry','report'],promote:['registry','report-id'],rollback:['registry','version'],status:['registry'],lock:[],
    'background-init':['settings','config'],'background-start':['config'],'background-status':['config'],'background-stop':['config']};
  if(!allowed[command]||Object.keys(options).some(k=>!allowed[command].includes(k)))throw Error('unknown command/argument');
  const need=k=>{if(!options[k])throw Error(`missing --${k}`);return options[k];};
  const read=file=>JSON.parse(fs.readFileSync(file,'utf8'));
  if(command==='lock'){console.log(JSON.stringify(sourceLock(root)));return;}
  if(command.startsWith('background-'))return import('./backgroundctl.mjs').then(({controlBackground})=>controlBackground(command,options))
    .then(result=>console.log(JSON.stringify(result,null,2)));
  const registry=path.resolve(need('registry')),store=new ExperienceStore(registry);
  let result;
  if(command==='init') {
    if(options['main-workflow']&&options['main-workflow']!=='yes')throw Error('main-workflow must be yes');
    result=store.init(sourceLock(root).sha256,{mainWorkflow:options['main-workflow']==='yes'});
  }
  else if(command==='status')result=store.read();
  else {
    const state=store.read();
    if(state.runtime_sha256!==sourceLock(root).sha256)throw Error('source changed since registry initialization; create a new registry and revalidate');
    if(command==='ingest')result=store.ingest(fs.readFileSync(need('snapshot')),need('provenance'));
    else if(command==='propose')result=store.propose(normalizeProposal(read(need('proposal'))));
    else if(command==='rebase')result=store.rebase(need('candidate'),need('lane'));
    else if(command==='evaluate')result=store.evaluate(read(need('report')));
    else if(command==='promote')result=store.promote(need('report-id'));
    else if(command==='rollback')result=store.rollback(need('version'));
    else if(command==='learning-context')result=store.learningContext();
    else if(command==='runtime-config') {
      if(options['learning-context']&&options['learning-context']!=='yes')throw Error('learning-context must be yes');
      result={config:runtimeConfig(state.versions[state.active],options.mode??'shadow'),
        registry_version_id:state.active,runtime_sha256:state.runtime_sha256,
        ...(options['learning-context']==='yes'?{learning_context:store.learningContext()}:{})};
    }
    else if(command==='prepare') {
      if(options.evaluation&&options.evaluation!=='yes')throw Error('evaluation must be yes');
      if(options.learn&&!['yes','no'].includes(options.learn))throw Error('learn must be yes or no');
      const id=options.version??state.active,version=state.versions[id];
      if(!version)throw Error('unknown experience version');
      if(options.version&&options.evaluation!=='yes')throw Error('explicit version requires --evaluation yes');
      const evaluation=options.evaluation==='yes';
      const config=prepareConfig(read(need('base-config')),version,{registry,mode:options.mode??'shadow',
        evaluation,learn:options.learn==='yes',runtime_sha256:state.runtime_sha256});
      fs.writeFileSync(need('out'),JSON.stringify(config,null,2)+'\n',{flag:'wx'});
      result={written:path.resolve(options.out),version:id,mode:options.mode??'shadow',evaluation,learning:options.learn==='yes'};
    }
  }
  console.log(JSON.stringify(result,null,2));
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  try{Promise.resolve(main(process.argv.slice(2))).catch(error=>{console.error(error.message);process.exitCode=1;});}
  catch(error){console.error(error.message);process.exitCode=1;}
}
