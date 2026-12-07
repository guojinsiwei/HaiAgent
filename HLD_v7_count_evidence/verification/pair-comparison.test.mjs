import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {compareObservedPairs} from '../src/pair-comparison.mjs';

const fixture=async name=>JSON.parse(await readFile(new URL('./decision-snippets/'+name,import.meta.url)));
const archive=await fixture('precutoff-input.json'),artifact=await fixture('e60-artifact.json');
const [columns,...actual]=artifact.contents.trim().split('\n').map(row=>row.split(','));
const original=archive.receipts.find(row=>row.id==='E15');
const compare=(rows,records=actual,cols=columns)=>compareObservedPairs(cols,records,rows);
test('archived E15 against E60 matches six unordered endpoint pairs, including reversed directions',()=>{
  assert.equal(archive.journal_sha256,artifact.journal_sha256);
  assert.deepEqual(compare(archive.receipts),{evidence_id:'E15',marker:'PC',shared_pair_count:6,artifact_only_pairs:[],prior_only_pairs:[]});
});
test('two substituted endpoint pairs produce exact differences on the same vertex set',()=>{
  const changed=actual.map(([a,b])=>[a,b]);
  changed[0]=['Y','M'];changed[1]=['R','D'];
  assert.deepEqual(compare(archive.receipts,changed),{evidence_id:'E15',marker:'PC',shared_pair_count:4,
    artifact_only_pairs:[['D','R'],['M','Y']],prior_only_pairs:[['R','U'],['U','Y']]});
});
const py=`python3 -c "import pandas as pd; import json; df=pd.read_csv('graph.csv'); pairs=df[['source','target']].values.tolist(); print('edges', json.dumps(pairs))"`;
const paired={id:'E2',command:py,stdout:'edges [["x","y"],["z","x"]]\n'};
const pairs=[['y','x'],['x','z']],cols=['source','target'];
test('a marked JSON array with a single input yields the same unordered comparison',()=>{
  assert.deepEqual(compare([paired],pairs,cols),{evidence_id:'E2',marker:'edges',shared_pair_count:2,artifact_only_pairs:[],prior_only_pairs:[]});
});
test('the actual CSV operand resolves to the requested input under the tool workdir and shell cd',()=>{
  const checked=row=>compareObservedPairs(cols,pairs,[row],'graph.csv','/app');
  assert.equal(compareObservedPairs(columns,actual,archive.receipts,archive.source,'/app')?.evidence_id,'E15');
  assert.equal(checked({...paired,command:py.replace("read_csv('graph.csv')","read_csv('other.csv'); print('graph.csv')")}),null);
  assert.equal(checked({...paired,arguments:{workdir:'/other'}}),null);
  assert.equal(checked({...paired,command:'cd ./nested && '+py}),null);
  assert.equal(checked({...paired,command:'cd /other && '+py}),null);
  assert.equal(checked({...paired,arguments:{workdir:'/other'},command:'cd /app && '+py})?.evidence_id,'E2');
  assert.equal(checked({...paired,command:'cd /other && '+py.replace("read_csv('graph.csv')","read_csv('/app/graph.csv')")})?.evidence_id,'E2');
});
test('ambiguous, incomplete, or unrelated evidence yields no comparison',()=>{
  for(const row of [
    {...paired,stdout:paired.stdout+'other [["x","y"],["z","x"]]'}, {...paired,stdout:'edges [["x","y"], ...]'},
    {...paired,stdout:'edges [["x","y"],["x","other"]]'}, {...paired,stdout_excerpt:true},
    {...paired,command:py.replace('json.dumps(pairs)',"[(1,2)]")},
    {...paired,command:py.replace("pairs=df[","other=pd.read_csv('other.csv'); pairs=other[")},
    {...paired,command:py.replace("pairs=df[","pairs=unbound[")},
    {...paired,command:py.replace("df[['source','target']].values.tolist()","df.merge(other)")},
    {...paired,command:py.replace("df[['source','target']]","df[['latitude','longitude']]")},
    {...paired,command:py.replace("print('edges'","pairs.clear(); print('edges'")},
    {...original,command:original.command.replace('tail -20 /tmp/pc.log','tail -20 /tmp/other.log')},
    {...original,stdout:original.stdout.replace('EXIT=0','EXIT=127'),rawHashes:null}
  ])assert.equal(compare([row],row.id==='E15'?actual:pairs,row.id==='E15'?columns:cols),null);
  assert.equal(compare([paired,{...paired,id:'E3',stdout:'edges [["x","y"],["z","y"]]'}],pairs,cols),null);
  assert.equal(compare([paired],pairs,['first','second']),null);
  assert.equal(compare([paired],pairs.concat([['x','y']]),cols),null);
});
