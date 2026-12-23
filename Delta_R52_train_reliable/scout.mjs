// Make equivalent listing and grep receipts deterministic before both DSH and
// the planner consume them. Preserve the original representations separately.
import {canonicalObservation} from './prefix.mjs';
import {appendFileSync} from 'node:fs';
import {join} from 'node:path';
export function scoutReceipt(directory,exec,result) {
  if(!['grep','glob','bash'].includes(exec.name)||!result||result.isError||result.error||
      result.meta?.truncated||result.meta?.truncatedByBytes||result.value?.truncated||result.value?.partial)return result;
  const {value,content}=result;
  const shell=exec.name==='bash';
  if(shell&&(value?.exitCode!==0||value?.signal||value?.stdout?.truncated||value?.stderr?.truncated||
      value?.stderr?.text||value?.timedOut||value?.aborted||value?.stopped))return result;
  const project=s=>canonicalObservation(exec.name,exec.arguments,s);
  const original=value?.stdout?.text;
  const adjusted=project(original);
  let changed=original!==adjusted;
  const parts=Array.isArray(content)?content.map(p=>{
    if(p.type!=='text'||typeof p.text!=='string')return p;
    const text=original&&changed&&p.text.includes(original)?p.text.replaceAll(original,()=>adjusted):project(p.text);
    if(text===p.text)return p;
    changed=true;
    return {...p,text};
  }):content;
  if(!changed)return result;
  appendFileSync(join(directory,'scout-originals.jsonl'),JSON.stringify({
    callId:exec.callId,tool:exec.name,time:Date.now(),content,stdout:original
  })+'\n',{mode:0o600});
  return {...result,content:parts,...(original!==adjusted?
      {value:{...value,stdout:{...value.stdout,text:adjusted}}}:{})};
}
