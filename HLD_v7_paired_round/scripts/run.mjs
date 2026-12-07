import {spawn} from 'node:child_process';
import {mkdir,mkdtemp,readFile,realpath,writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import path from 'node:path';
import {parseArgs} from 'node:util';
import {readTaskInstruction} from '../src/task-instruction.mjs';

const {values} = parseArgs({options:{
  workspace:{type:'string'}, 'audit-dir':{type:'string'}, 'task-file':{type:'string'},
  'route-patch':{type:'string'}, check:{type:'boolean'}, help:{type:'boolean',short:'h'}
}});
if (values.help) {
  console.log('node scripts/run.mjs --workspace DIR --audit-dir DIR [--task-file RELATIVE_PATH] [--route-patch FILE] [--check]\nWithout --task-file, DSH reads the public task on standard input. --check validates the real headless profile without a model call.');
  process.exit(0);
}
if (!values.workspace || !values['audit-dir']) throw Error('Specify --workspace and --audit-dir (outside the task workspace).');
const cwd=await realpath(values.workspace);
function checkAuditLocation(dir) {
  const rel=path.relative(cwd,dir);
  if (!path.isAbsolute(rel) && rel!=='..' && !rel.startsWith('..'+path.sep))
    throw Error('The audit directory must be outside the task workspace.');
}
const destination=path.resolve(values['audit-dir']);
checkAuditLocation(destination);
const instruction=await readTaskInstruction(cwd,values['task-file']);
const extraPatch=values['route-patch'] && await realpath(values['route-patch']);
await mkdir(destination,{recursive:true});
const auditBase=await realpath(destination);
checkAuditLocation(auditBase);
const audit=await mkdtemp(path.join(auditBase,'hld-'));
const policy=new URL('../src/plugin.mjs',import.meta.url).href;
const transport=new URL('../src/transport-recovery.mjs',import.meta.url).href;
const optionsPlugin=new URL('request-options.mjs',import.meta.url).href;
const template=await readFile(new URL('../config/headless.patch.yml',import.meta.url),'utf8');
const patchPath=path.join(audit,'headless.patch.yml');
await writeFile(patchPath,template.replace('__HLD_PLUGIN_URL__',JSON.stringify(policy))
  .replace('__HLD_TRANSPORT_URL__',JSON.stringify(transport))
  .replace('__HLD_OPTIONS_URL__',JSON.stringify(optionsPlugin)),{flag:'wx'});
const bin=createRequire(import.meta.url).resolve('@deepseek-ai/dsh/lib/bin.js');
const args=[bin,'--profile','headless','--patch',patchPath];
if (extraPatch) args.push('--patch',extraPatch);
args.push(...(values.check?['--dump-config-schema']:['--json','-']));
const env={...process.env,DSH_HOME:path.join(audit,'dsh-home'),KZ_WORKSPACE:cwd,
  KZ_AUDIT_DIR:path.join(audit,'kz'),KZ_TASK_INSTRUCTION_PATH:values['task-file']??'',
  KZ_TRANSPORT_AUDIT_PATH:path.join(audit,'transport.jsonl'),HLD_PLANNER_PROTOCOL:'3'};
console.error('HLD run directory: '+audit);
const child=spawn(process.execPath,args,{cwd,env,stdio:[
  instruction && !values.check?'pipe':'inherit',values.check?'ignore':'inherit','inherit']});
if (instruction && !values.check) {
  child.stdin.on('error',error=>{if(error.code!=='EPIPE')throw error;});
  child.stdin.end(instruction.text);
}
const forward=signal=>{if(child.exitCode===null && child.signalCode===null)child.kill(signal);};
const onInt=()=>forward('SIGINT'),onTerm=()=>forward('SIGTERM');
process.on('SIGINT',onInt);
process.on('SIGTERM',onTerm);
try {
  const code=await new Promise((resolve,reject)=>{
    child.once('error',reject);
    child.once('close',(status,signal)=>resolve(status??(signal==='SIGINT'?130:1)));
  });
  process.exitCode=code;
  if (values.check && code===0) console.log('DSH headless profile and plugin schemas loaded.');
} finally {
  process.off('SIGINT',onInt);
  process.off('SIGTERM',onTerm);
}
