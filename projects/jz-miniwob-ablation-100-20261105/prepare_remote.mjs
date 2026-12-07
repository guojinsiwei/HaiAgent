import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const root=path.dirname(fileURLToPath(import.meta.url));
const origin=path.resolve(root,'../miniwob-20261105');
const {runtimeConfig}=await import(pathToFileURL(origin+'/runtime/cli.mjs'));
const {makeArms}=await import(pathToFileURL(origin+'/runtime/ablation/prepare.mjs'));
const {sourceLock}=await import(pathToFileURL(origin+'/runtime/lib/source-lock.mjs'));
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const store=read(origin+'/registry/experience-store.json');
const learned=store.versions['98edcb2fb9c8b372d331460c0e5945d27b963bd0da50b123abf5b3355660bd0a'];
if(!learned||learned.quarantined)throw Error('Expected real-model candidate');
const lock=sourceLock(origin+'/runtime');
if(lock.sha256!==read(origin+'/source-lock.json').sha256)throw Error('Source drift');
const manifest=read(root+'/manifest.json'),training=new Set(learned.training_tasks);
if(manifest.tasks.some(t=>training.has(t.id)))throw Error('Training leakage');
const base=read(origin+'/miniwob-form-sequence-3-20261105-config.json');
const arms=makeArms(base,runtimeConfig(learned,'enforce'),runtimeConfig(store.versions[store.active],'enforce'));
fs.mkdirSync(root+'/configs');
for(const name of ['full','without_local','without_task']) {
  const cfg=arms[name];cfg.collaboration_source_sha256=lock.sha256;
  fs.writeFileSync(root+'/configs/'+name+'.json',JSON.stringify(cfg,null,2));
}
fs.writeFileSync(root+'/frozen-version.json',JSON.stringify({runtime_sha256:lock.sha256,candidate_id:learned.id,
  candidate_published:false,evaluation_only:true,training_tasks:learned.training_tasks,training_snapshots:learned.training_snapshots,
  graph:learned.workflow,experience_kinds:learned.experiences.map(e=>e.kind)},null,2));
console.log(JSON.stringify({prepared:true,arms:3,tasks:manifest.tasks.length,runtime_sha256:lock.sha256}));
