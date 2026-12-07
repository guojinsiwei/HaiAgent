import {createHash} from 'node:crypto';
import {readdir,readFile} from 'node:fs/promises';

const sha=value=>createHash('sha256').update(value).digest('hex');
export const treeDigest=files=>sha(JSON.stringify(files));

export async function modules(root) {
  const names=(await readdir(root)).filter(name=>name.endsWith('.mjs')).sort();
  return Object.fromEntries(await Promise.all(names.map(async name=>[name,sha(await readFile(new URL(name,root)))])));
}
