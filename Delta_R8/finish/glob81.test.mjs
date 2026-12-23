import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {reconcile} from './glob81.mjs';
function page(names,sub){
  return names+'\n\n(Showing 2 of 4 paths. Full sorted result stored at: /tmp/dsh-spill-'+
    sub+'/session-aaa/abc-glob-results.txt. Use read with offset/limit, or grep this path to search within it.)';
}
const record={text:page('c\na','orig'),inventory:createHash('sha256').update('a\nb\nc\nd').digest('hex')};
const live=page('d\nb','live');
test('full set verified, original page and continuation are consistent',()=>{
  assert.deepEqual(reconcile(live,record,'d\nb\nc\na\n'),{
    file:'/tmp/dsh-spill-orig/session-aaa/abc-glob-results.txt',body:'c\na\nb\nd\n'});
});
test('reject missing, duplicate, renamed or foreign entries',()=>{
  for(const s of ['d\nb\na','d\nb\na\na','d\nb\ne\na'])
    assert.throws(()=>reconcile(live,record,s));
  assert.throws(()=>reconcile(page('e\nb','live'),record,'a\nb\nc\nd'));
});
test('missing temporary spill requires a full matching checkout',()=>{
  const s='d\nb\n\n(Showing 2 of 4 paths. The complete result could not be saved; narrow pattern or path to see more.)';
  assert.equal(reconcile(s,record,'a\nb\nc\nd').body,'c\na\nb\nd');
  assert.throws(()=>reconcile(s,record,'a\nb\nc\ne'));
});
test('reject an unverified filename or a foreign path',()=>{
  for(const text of [page('e\na','orig'),page('c\na','../elsewhere')])
    assert.throws(()=>reconcile(live,{...record,text},'d\nb\nc\na'));
});
