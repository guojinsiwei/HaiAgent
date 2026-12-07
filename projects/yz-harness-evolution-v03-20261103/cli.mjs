import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
export const root=path.dirname(fileURLToPath(import.meta.url));
export const sha=b=>createHash('sha256').update(b).digest('hex');
export function sourceLock(dir) {
  const rows=[];
  function walk(folder){for(const e of fs.readdirSync(folder,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name))){
    if(['__pycache__','.pytest_cache','node_modules','.test-tmp'].includes(e.name))continue;
    const p=path.join(folder,e.name);
    if(e.isDirectory())walk(p);else if(e.isFile()&&/\.(mjs|py|json)$/.test(e.name))rows.push({path:path.relative(dir,p).replaceAll('\\','/'),sha256:sha(fs.readFileSync(p))});
  }}walk(dir);return {sha256:sha(JSON.stringify(rows)),files:rows};
}
export function prepare(base,mode='shadow') {
  if(!['off','shadow','enforce'].includes(mode))throw Error('mode must be off, shadow, or enforce');
  const config=structuredClone(base);
  for(const key of ['evolution_policy','evolution_mode','capture_evolution_cuts','evolution_source_sha256','context_evolution','context_evolution_source_sha256'])delete config[key];
  if(mode!=='off'){
    if(config.structured_context!==true||config.adaptive_recovery!==true)throw Error('context evolution requires structured_context and adaptive_recovery already enabled');
    config.context_evolution={schema_version:1,mode,min_samples:2};
    config.context_evolution_source_sha256=sourceLock(path.join(root,'yz_source')).sha256;
  }
  return config;
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 try {
  const [command,...args]=process.argv.slice(2),opts={};
  for(let i=0;i<args.length;i+=2){if(!args[i].startsWith('--')||!args[i+1])throw Error('use --key value');opts[args[i].slice(2)]=args[i+1];}
  if(!['prepare','rollback'].includes(command)||!opts['base-config']||!opts.out)throw Error('prepare|rollback --base-config FILE --out NEW_FILE [--mode shadow|enforce|off]');
  if(fs.existsSync(opts.out))throw Error('fresh destination required');
  const result=prepare(JSON.parse(fs.readFileSync(opts['base-config'])),command==='rollback'?'off':opts.mode??'shadow');
  fs.mkdirSync(path.dirname(path.resolve(opts.out)),{recursive:true});fs.writeFileSync(opts.out,JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({written:path.resolve(opts.out),mode:result.context_evolution?.mode??'off',starts_tasks:false,changes_models:false}));
 }catch(e){console.error(e.message);process.exitCode=1;}
}
