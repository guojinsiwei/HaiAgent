import assert from 'node:assert/strict';
import test from 'node:test';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import {newFailureSince} from '../src/submission-review.mjs';

const lock=JSON.parse(readFileSync(new URL('./source-lock.json',import.meta.url)));
const hash=data=>createHash('sha256').update(data).digest('hex');
const candidate=new URL('../src/',import.meta.url);
const baseline=new URL('../../HLD_cli/.runtime/historical-baseline/src/',import.meta.url);
function tree(dir) {
  return Object.fromEntries(readdirSync(dir).sort().map(name=>[name,hash(readFileSync(new URL(name,dir)))]));
}
test('source bytes, changed module list and pre-submission integration hook match the local candidate contract',()=>{
  const before=tree(baseline),after=tree(candidate);
  assert.equal(hash(JSON.stringify(before)),lock.frozen);
  assert.equal(hash(JSON.stringify(after)),lock.candidate);
  assert.deepEqual(after,lock.files);
  assert.deepEqual(Object.keys(after).filter(p=>after[p]!==before[p]),[
    'diagnostic-feedback.mjs','full-integration.mjs','full-task.mjs','plugin.mjs','public-contract.mjs',
    'review-policy.mjs','review-stability.mjs','review-workspace.mjs','semantic-planner.mjs',
    'structured-context.mjs','submission-review.mjs','terminal.mjs','verification-receipt.mjs','workspace.mjs'
  ]);
  const prelude=dir=>readFileSync(new URL('full-integration.mjs',dir),'utf8')
    .split("ctx.on('agent/turn-stopping'")[0].split('export const FULL_INSTRUCTION')[1];
  assert.ok(prelude(candidate)?.length>0);
  assert.equal(prelude(candidate),prelude(baseline));
});

test('an identical old failed command does not reopen review, newly observed failure does',()=>{
  const f={command:'run-check',complete:true,executed:true,exitCode:1,stdout:'A',stderr:''};
  const s={E1:{...f,id:'E1'},E2:{...f,id:'E2'}};
  assert.equal(newFailureSince(s,2),false);
  s.E2.stdout='B';assert.equal(newFailureSince(s,2),true);
});
