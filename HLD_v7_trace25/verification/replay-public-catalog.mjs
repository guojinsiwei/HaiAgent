// Supply a JSON object {task: original instruction} on stdin, or a campaign root
// on the archive host (reads historical-control.json and dependencies/official).
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { requirementCatalog } from '../src/public-contract.mjs';
import { requirementCatalog as parentCatalog } from '../../HLD_v7_paired_repair/src/public-contract.mjs';

const audit = JSON.parse(readFileSync(new URL('paired-traces.json',import.meta.url)));
const names = Object.keys(audit.pairs).sort();
const root = process.argv[2];
const supplied = root ? null : JSON.parse(readFileSync(0,'utf8'));
const changes = {}, hashes = {};
for(const task of names) {
  const instruction = root ? readFileSync(path.join(root,'dependencies','official','tasks',task,'instruction.md'),'utf8') : supplied[task];
  assert.equal(typeof instruction,'string');
  hashes[task] = createHash('sha256').update(instruction).digest('hex');
  const old = parentCatalog(instruction,{includeProse:true});
  const current = requirementCatalog(instruction,{includeProse:true});
  assert.deepEqual(current.slice(0,old.length),old);
  const added = current.slice(old.length).map(item=>item.quote);
  assert(added.every(quote=>instruction.includes(quote)));
  if(added.length)changes[task]=added;
}
assert.equal(names.length,25);
assert.deepEqual(Object.keys(changes),['log-summary-date-ranges','raman-fitting','sparql-university']);
assert(changes['raman-fitting'].some(quote=>quote.startsWith('Fit the G and 2D Peak')));
console.log(JSON.stringify({compared:names.length,existing_ids_preserved:true,instruction_sha256:hashes,added:changes},null,2));
