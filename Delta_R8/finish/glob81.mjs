// Replay a truncated glob only after validating the full live spill. Both arms
// get the recorded first page and an accessible continuation in their own /tmp.
import {createHash} from 'node:crypto';
import {dirname,join} from 'node:path';
import {readdirSync,writeFileSync,mkdirSync} from 'node:fs';
const sha=s=>createHash('sha256').update(s).digest('hex');
function check(b,msg){if(!b)throw Error('glob replay: '+msg);}
function page(text) {
  const m=/^([^\r]+)\n\n\(Showing (\d+) of (\d+) paths\. Full sorted result stored at: (\/tmp\/dsh-spill-[a-zA-Z0-9_-]+\/session-[a-f0-9]+\/[a-f0-9]+-glob-results\.txt)\. Use read with offset\/limit, or grep this path to search within it\.\)$/u.exec(text);
  check(m,'invalid page');
  const names=m[1].split('\n');
  check(names.length===Number(m[2]) && new Set(names).size===names.length,'invalid preview');
  return {names,count:Number(m[3]),file:m[4]};
}
function collect(rel='') {
  const names=[];
  for(const entry of readdirSync(join('/testbed',rel),{withFileTypes:true})){
    if(!rel && entry.name==='.git')continue;
    const name=rel+entry.name;
    if(entry.isDirectory())names.push(...collect(name+'/'));
    else {check(entry.isFile(),'unexpected entry');names.push(name);}
  }
  return names;
}
export function reconcile(live,record,spill) {
  const original=page(record.text);
  const failed=/^([^\r]+)\n\n\(Showing (\d+) of (\d+) paths\. The complete result could not be saved; narrow pattern or path to see more\.\)$/u.exec(live);
  const current=failed?{names:failed[1].split('\n'),count:Number(failed[3])}:page(live);
  if(failed)check(current.names.length===Number(failed[2]),'bad count');
  const names=spill.replace(/\n$/u,'').split('\n'),pool=new Set(names);
  check(names.length===pool.size && pool.size===original.count && current.count===original.count &&
    current.names.length===original.names.length,'count drift');
  check(sha([...pool].sort().join('\n'))===record.inventory,'inventory drift');
  check(new Set(current.names).size===current.names.length && current.names.every(x=>pool.has(x))
    && original.names.every(x=>pool.has(x)),'page drift');
  for(const n of original.names)pool.delete(n);
  return {file:original.file,body:[...original.names,...[...pool].sort()].join('\n')+(spill.endsWith('\n')?'\n':'')};
}
export function restore(directory,exec,result,record){
  if(exec.name!=='glob'||exec.callId!==record.id)return result;
  try{
    check(exec.arguments.path==='/testbed' && exec.arguments.pattern==='**/*' &&
      Object.keys(exec.arguments).length===2 && !result.isError && !result.error &&
      result.content.length===1 && result.content[0].type==='text','unexpected invocation');
    const live=result.content[0].text;
    // DSH's own temporary file is optional and can be absent. This exact glob
    // covers every regular file of the original, symlink-free checkout.
    const spill=collect().sort().join('\n')+'\n';
    const {file,body}=reconcile(live,record,spill);
    mkdirSync(dirname(dirname(file)),{mode:0o700});
    mkdirSync(dirname(file),{mode:0o700});
    writeFileSync(file,body,{mode:0o600,flag:'wx'});
    writeFileSync(join(directory,'glob-page-proof.json'),JSON.stringify({
      callId:exec.callId,live,inventory:record.inventory,original_sha256:sha(record.text),
      checkout_sha256:sha(spill),continuation_sha256:sha(body)
    }),{mode:0o600,flag:'wx'});
    return {...result,content:[{...result.content[0],text:record.text}]};
  }catch(e){
    writeFileSync(join(directory,'glob-page-error.json'),JSON.stringify({
      error:e.message,keys:Object.keys(result),args:exec.arguments,
      end:result.content?.[0]?.text?.slice(-250)
    }),{mode:0o600,flag:'wx'});
    throw e;
  }
}
