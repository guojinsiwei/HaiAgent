import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
const sha = x => createHash('sha256').update(x).digest('hex');
export function sourceLock(root) {
  function walk(dir) {
    return fs.readdirSync(dir,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name)).flatMap(e=>{
      if(e.isSymbolicLink()||e.name==='__pycache__')return [];
      const p=path.join(dir,e.name);
      return e.isDirectory()?walk(p):[{path:path.relative(root,p).replaceAll('\\','/'),sha256:sha(fs.readFileSync(p))}];
    });
  }
  const entries=walk(root);
  return {schema_version:1,files:entries,sha256:sha(JSON.stringify(entries))};
}
