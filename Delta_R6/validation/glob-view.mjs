// Both new arms use the same page of the same complete public DSH listing.
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync,lstatSync,realpathSync,appendFileSync} from 'node:fs';
import {join} from 'node:path';
import {scoutReceipt as project} from './scout-base.mjs';
const sha=s=>createHash('sha256').update(s).digest('hex');
export function scoutReceipt(dir,exec,raw){
  const item=project(dir,exec,raw);
  if(exec.name!=='glob'||!item||item.isError||item.error)return item;
  const text=item.content?.[0]?.text;
  if(typeof text!=='string'||item.content.length!==1||!text.includes('Full sorted result stored at:'))return item;
  const m=/^([\s\S]+?)\n\n\(Showing (\d+) of (\d+) paths\. Full sorted result stored at: (\/tmp\/dsh-spill-[\w-]+\/session-[\w-]+\/[\w-]+-glob-results\.txt)\. Use read with offset\/limit, or grep this path to search within it\.\)$/.exec(text);
  if(!m)return item;
  const [,page,n,total,file]=m;
  if(realpathSync(file)!==file||!lstatSync(file).isFile()||lstatSync(file).size>16777216)return item;
  const original=readFileSync(file,'utf8');
  const paths=original.split('\n');
  if(paths.length!==Number(total)||Number(n)>=paths.length||paths.slice(0,Number(n)).join('\n')!==page||
     paths.some(v=>!v||v.includes('\r')||v.includes('\0'))||new Set(paths).size!==paths.length)return item;
  const sorted=[...paths].sort(),full=sorted.join('\n');
  const stable='/tmp/kz-glob-'+sha(full)+'.txt';
  try{writeFileSync(stable,full,{flag:'wx',mode:0o600})}catch(e){
    if(e.code!=='EEXIST'||!lstatSync(stable).isFile()||readFileSync(stable,'utf8')!==full)throw e;
  }
  const view=sorted.slice(0,Number(n)).join('\n')+text.slice(page.length).replace(file,stable);
  appendFileSync(join(dir,'glob-views.jsonl'),JSON.stringify({callId:exec.callId,source:sha(original),
    sorted:sha(full),page:sha(view),paths:paths.length,displayed:Number(n)})+'\n');
  return {...item,content:[{...item.content[0],text:view}]};
}
