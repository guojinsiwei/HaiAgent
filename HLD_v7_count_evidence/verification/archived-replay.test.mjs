import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';
import {advanceReceiptWindow} from '../src/route-receipts.mjs';

const fixtures=new URL('./fixtures/',import.meta.url);
const trials=JSON.parse(gunzipSync(readFileSync(new URL('archived-receipts.json.gz',fixtures))));
const golden=JSON.parse(readFileSync(new URL('replay-expectations.json',fixtures)));
assert.equal(Object.keys(trials).length,58);
assert.deepEqual(Object.keys(trials).sort(),Object.keys(golden).sort());

for (const [name,trial] of Object.entries(trials)) {
  test('recorded receipt windows: '+name,()=>{
    assert.equal(trial.sha256,golden[name].sha256);
    let window=null,first=null;
    const observed=[];
    for (const row of trial.rows) {
      window=advanceReceiptWindow(window,row);
      if (!window) continue;
      if (window.count===1) first=row.id;
      if (window.count===6) observed.push([first,row.id,row.id]);
      if (window.count>6) observed.at(-1)[2]=row.id;
    }
    assert.deepEqual(observed,golden[name].windows);
  });
}
