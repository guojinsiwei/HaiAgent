import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {auditForkRecords, policies} from '../evolution/fork-selection.mjs';
import {verifyPromotion} from '../evolution/verify-promotion.mjs';

const hash = value => createHash('sha256').update(value).digest('hex');
function fork(task, reason) {
  const keep = {action:'continue',reason:'native_window'};
  const choices = {fixed:keep,late:keep,early:{action:'review',reason}};
  return {task,decisions:{continue:choices,review:choices},
    sources:{continue:{reward:0,tokens:120},review:{reward:1,tokens:150}}};
}

test('deployment verifies the selected parameters and the observations that justify both enabled triggers', t=>{
  const dir=mkdtempSync(path.join(tmpdir(),'delta-promotion-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  const records=[fork('a','blocked_operation'),fork('b','blocked_operation'),
    fork('c','repeated_route_reads'),fork('d','repeated_route_reads')];
  function register(rows, overrides={}) {
    const raw=JSON.stringify(rows);
    writeFileSync(path.join(dir,'fork-development.json'),raw);
    const audit=auditForkRecords(rows);
    const selection={schema:2,...audit,developmentTasks:rows.map(row=>row.task),selectedPolicy:policies[audit.selected],
      decision:audit.selected==='fixed'?'keep-fixed':'promote',dataSha256:hash(raw),...overrides};
    writeFileSync(path.join(dir,'selection.json'),JSON.stringify({...selection,selectionId:hash(JSON.stringify(selection))}));
  }
  register(records);
  assert.equal(verifyPromotion(dir),'early');
  register(records,{selectedPolicy:policies.late});
  assert.throws(()=>verifyPromotion(dir),/parameters changed/);
  register(records.slice(2),{selected:'early',selectedPolicy:policies.early,decision:'promote'});
  assert.throws(()=>verifyPromotion(dir),/recomputed selection/);
  register(records.slice(2));
  assert.throws(()=>verifyPromotion(dir),/retains fixed/);
  register(records,{schema:1});
  assert.throws(()=>verifyPromotion(dir),/predates/);
});
