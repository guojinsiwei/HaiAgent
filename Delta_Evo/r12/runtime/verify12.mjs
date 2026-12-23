// Inspect published files, then replay only the learned matching decision. Historical
// views are not independent trials, and may be ineligible when running live.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const [bundle,contexts]=process.argv.slice(2);
assert(bundle && contexts,'node verify12.mjs <bundle> <contexts.json>');
const read=path=>JSON.parse(readFileSync(path,'utf8'));
const hash=data=>createHash('sha256').update(data).digest('hex');
const tree=join(bundle,'frozen_delta');
const published=read(join(bundle,'release.json'));
const files=Object.fromEntries(readdirSync(tree).filter(x=>x.endsWith('.mjs')).sort().map(
    x=>[x,hash(readFileSync(join(tree,x)))]));
assert.equal(Object.keys(files).length,47);
assert.deepEqual(files,published.files);
assert.equal(hash(JSON.stringify(files)),published.source);
const policy=join(bundle,'policy.json');
assert.equal(hash(readFileSync(policy)),published.policy_sha256);
const data=read(contexts);
assert.equal(data.source['features.mjs'],files['features.mjs'],'extractor changed after ingestion');
const mod=name=>import(pathToFileURL(join(tree,name+'.mjs')));
const {FEATURE_NAMES}=await mod('features');
const {modelId,select}=await mod('selector12');
assert.equal(modelId,published.model_sha256);
assert.deepEqual(read(policy),{workflow:{rules:[{model_sha256:modelId}]}});
assert.deepEqual(data.features,FEATURE_NAMES);

const result={source:published.source,model:modelId,trajectories:data.rows.length,
  points:0,by_kind:Object.create(null),by_domain:Object.create(null),by_phase:Object.create(null),matches:Object.create(null)};
const outcomes={opening:[],route:[]};
function count(table,key,reason) {
  const row=table[key]??=Object.create(null);
  row[reason]=(row[reason]??0)+1;
}
for (const row of data.rows) {
  for (const {x,kind,phase='route'} of row.points) {
    assert.equal(typeof x,'string');
    assert.equal(x.length,FEATURE_NAMES.length);
    assert(/^[01]+$/.test(x),'expected binary features');
    const {id,reason,steps}=select(Object.fromEntries(FEATURE_NAMES.map((k,i)=>[k,Number(x[i])])),phase);
    outcomes[phase].push(!steps?'native':steps.includes('deepen')?'deepen':'contrast');
    result.points++;
    count(result.by_kind,kind,reason);
    count(result.by_phase,phase,reason);
    count(result.by_domain,row.domain,reason);
    if(steps)count(result.matches,id,kind);
  }
}
result.actions_sha256=Object.fromEntries(Object.entries(outcomes).map(([k,v])=>[k, hash(JSON.stringify(v))]));
console.log(JSON.stringify(result));
