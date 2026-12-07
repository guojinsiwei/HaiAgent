import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {lstat, mkdir, mkdtemp, realpath, rm, symlink, writeFile} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {boundedDistinctRecordValues,measureCsvRecords} from '../src/csv-measurement.mjs';
import {dependencyState} from '../src/workspace.mjs';

async function workspace(t) {
  const root = await mkdtemp(path.join(await realpath(os.tmpdir()),'hld-csv-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  async function install(name,contents) {
    await writeFile(path.join(root,name),contents);
    return (await dependencyState(root,[name]))[name];
  }
  return {root,install};
}

test('counts six identical rows and six distinct records independently using the native file fingerprint',async t=>{
  const {root,install} = await workspace(t), source='learned_dag.csv';
  const duplicate = await install(source,'to,from\n'+'A,U\n'.repeat(6));
  const one = await measureCsvRecords(root,source,duplicate);
  assert.deepEqual([one.kind,one.source,one.fingerprint,one.columns,one.rows,one.distinct_records],
    ['csv_record_counts',source,duplicate,['to','from'],6,1]);
  assert.deepEqual(one.distinct_record_values,[['A','U']]);
  const fresh = await install(source,'to,from\n'+['A','B','C','D','E','F'].map(x=>x+',U').join('\n'));
  const six = await measureCsvRecords(root,source,fresh);
  assert.deepEqual([six.rows,six.distinct_records],[6,6]);
  assert.deepEqual(six.distinct_record_values,['A','B','C','D','E','F'].map(n=>[n,'U']));
  assert.equal(await measureCsvRecords(root,source,duplicate),null);
});

test('measures parsed text tuples with BOM, CRLF, embedded quotes and newlines, empty cells and terminal delimiters',async t=>{
  const {root,install} = await workspace(t), source='records.csv';
  const csv = '\uFEFF"left",right\r\n"a,b","c""d"\r\n"a,b","c""d"\r\n"a\r\nb",c\r\n01,x\r\n1,x\r\n,\r\n"",""\r\nz,';
  const report = await measureCsvRecords(root,source,await install(source,csv));
  assert.deepEqual([report.columns,report.rows,report.distinct_records],[['left','right'],8,6]);
  assert.equal(report.distinct_record_values,undefined);
  const header = await measureCsvRecords(root,source,await install(source,'id,value\n'));
  assert.equal(header.rows,0);
  assert.equal(header.distinct_records,0);
  assert.deepEqual(header.distinct_record_values,[]);
});

test('only a small complete set of printable record values is surfaced',async t=>{
  const {root,install} = await workspace(t), source='records.csv';
  const largeText = Array.from({length:8},(_,i)=>[String(i).padEnd(40,'a'),'b'.repeat(40)].join(','));
  for (const csv of [
    'a\n'+Array(9).fill('x').join('\n'), 'a,b,c,d,e\n1,2,3,4,5',
    'a\n'+'x'.repeat(41), 'a\n"a\nb"', 'a\na\tb', 'a\nb\u2028c',
    ['a,b',...largeText].join('\n'),
  ]) {
    const measurement=await measureCsvRecords(root,source,await install(source,csv));
    assert.ok(measurement);
    assert.equal(measurement.distinct_record_values,undefined);
  }
});

test('bounded values must be complete distinct dense tuples and are copied before storage',()=>{
  const input=[['a'],['b']], copied=boundedDistinctRecordValues(input,2,2,['col']);
  input[0][0]='changed';
  assert.deepEqual(copied,[['a'],['b']]);
  for(const rows of [[['a'],['a']],[['a'],['a','b']],[['a'],new Array(1)],new Array(2),[['a']],[['a'],['b\u0001']]])
    assert.equal(boundedDistinctRecordValues(rows,2,2,['col']),undefined);
  assert.equal(boundedDistinctRecordValues([['a']],1,1,new Array(1)),undefined);
  assert.deepEqual(boundedDistinctRecordValues([],0,0,['col']),[]);
});

test('refuses partial, ambiguous or oversized tables',async t=>{
  const {root,install} = await workspace(t), source='records.csv';
  const bad = ['',',b\nx,y','a,a\nx,y','a,b\nx','a,b\nx,y,p','a,b\nx,y\n\nx,y','a,b\rx,y','a,b\n"x,z',
    'a,b\n"x"oops,y','a,b\nx,y\u0000','a,b\nA,B\r',Buffer.from([0x61,0x0a,0xff]),
    ['header',...Array(10001).fill('x')].join('\n'),'a\n'+'x'.repeat(512*1024)];
  for(const csv of bad) assert.equal(await measureCsvRecords(root,source,await install(source,csv)),null);
});

test('only eligible, fingerprinted regular files inside the task root are measured',async t=>{
  const {root,install} = await workspace(t), source='records.csv';
  const pin = await install(source,'name\na\n');
  for(const key of ['unknown','missing','file:'+'0'.repeat(64),null])
    assert.equal(await measureCsvRecords(root,source,key),null);
  for(const target of ['../records.csv','.git/x.csv','tests/x.csv','verifier.csv','SECRETS/', 'api_key.csv',
      'hidden-tests/x.csv',path.join(root,source),'@artifacts/root1/records.csv','x.csv:stream','CON.csv']) {
    assert.equal(await measureCsvRecords(root,target,pin),null);
  }
  await install('api_key.csv','name\na\n');
  assert.equal(await measureCsvRecords(root,'api_key.csv',pin),null);
  await mkdir(path.join(root,'actual'));
  await install('actual/nested.csv','name\na\n');
  await symlink(path.join(root,'actual'),path.join(root,'link'),process.platform==='win32'?'junction':'dir');
  assert.equal(await measureCsvRecords(root,'link/nested.csv',pin),null);
  assert.equal(await measureCsvRecords(path.join(root,'link'),'nested.csv',pin),null);
  const mode = (await lstat(path.join(root,source))).mode;
  assert.equal(pin,'file:'+createHash('sha256').update(String(mode)).update('name\na\n').digest('hex'));
});
