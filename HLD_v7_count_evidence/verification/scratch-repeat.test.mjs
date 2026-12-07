import assert from 'node:assert/strict';
import test from 'node:test';
import {comparisonFamily} from '../src/route-receipts.mjs';
import {replay} from './scratch-replay.mjs';

const family=command=>comparisonFamily({command});
const staged=(root,source='/app/input',body='cat data/input')=>
  'cd /tmp && rm -rf '+root+' && mkdir -p '+root+'/data && cp '+source+' '+root+'/data/ && cd '+root+' && '+body;

test('archived COBOL proposals remain distinct actions but one repeated measurement family',()=>{
  const result=replay();
  assert.equal(result.original_keys,45);
  assert.equal(result.repeat_families,1);
  assert.deepEqual(result.events.filter(e=>e.kind==='plateau').map(e=>e.id),['E46']);
  assert.deepEqual(result.events.filter(e=>e.kind==='first_advisory').map(e=>e.id),['E48']);
  assert.deepEqual(result.events.filter(e=>e.kind==='cited_retry').map(e=>e.id),['E53','E59','E65','E71','E77','E83']);
  assert.equal(result.independent_comparison_admitted,true);
});

test('only literal scratch output operands can alias; quoted input, payload and traversal keep separate identities',()=>{
  for(const q of ['',"'","\u0022"]) {
    const shell=n=>'cd '+q+'/tmp'+q+' && rm -rf '+q+'work'+n+q+' && mkdir -p '+q+'work'+n+'/data'+q+
      ' && cp /app/data/input '+q+'work'+n+'/data/'+q+' && cd '+q+'work'+n+q+' && cat data/input';
    assert.equal(family(shell(1)),family(shell(2)));
  }
  const a='work1',b='work2';
  for(const pair of [
    [staged(a,'/data/input1'),staged(b,'/data/input2')],
    [staged(a,'/tmp/work1'),staged(b,'/tmp/work2')],
    [staged(a,'"/dataset/file1"'),staged(b,'"/dataset/file2"')],
    [staged(a,'/app/input',"printf 'work1'"),staged(b,'/app/input',"printf 'work2'")],
    [staged(a,'/app/input','cat data/sample1'),staged(b,'/app/input','cat data/sample2')],
    [staged(a).replace('cd /tmp','cd /data'),staged(b).replace('cd /tmp','cd /data')],
    [staged(a).replace('mkdir -p work1/data','mkdir -p work1/../data'),staged(b).replace('mkdir -p work2/data','mkdir -p work2/../data')],
    [staged(a).replace('rm -rf work1 && ',''),staged(b).replace('rm -rf work2 && ','')],
    [staged(a),staged('work@serial')],
    [staged(a).replace('cp /app/input','echo cp /app/input'),staged(b).replace('cp /app/input','echo cp /app/input')],
  ]) assert.notEqual(family(pair[0]),family(pair[1]),JSON.stringify(pair));
});
