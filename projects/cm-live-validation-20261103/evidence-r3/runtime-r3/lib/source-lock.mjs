import fs from 'node:fs';
import path from 'node:path';
import {sha256} from './feedback.mjs';

export function sourceLock(root) {
  const files=[];
  function walk(dir) {
    for(const entry of fs.readdirSync(dir,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name,'en'))) {
      if(['node_modules','__pycache__','.test-tmp','artifacts','registry'].includes(entry.name))continue;
      const file=path.join(dir,entry.name);
      if(entry.isDirectory())walk(file);
      else if(entry.isFile()&&/\.(mjs|py)$/.test(file))files.push({path:path.relative(root,file).replaceAll('\\','/'),sha256:sha256(fs.readFileSync(file))});
    }
  }
  walk(root);
  return {sha256:sha256(JSON.stringify(files)),files};
}
