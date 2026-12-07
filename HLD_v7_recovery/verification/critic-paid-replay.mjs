// Re-ask the first recorded Critic for each pilot task, without executing its proposed commands.
import {readFile, writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {CRITIC_V4, normalizeCritic, requirementCatalog} from '../src/public-contract.mjs';
import {parseRoleOutput} from '../src/roles.mjs';
import {preflightChecks} from '../src/review-policy.mjs';

const local = name => new URL(name, import.meta.url);
const fixture = JSON.parse(await readFile(local('critic-first-inputs.json'), 'utf8'));
assert.deepEqual(fixture.map(row => row.task).sort(), ['db-wal-recovery','distribution-search']);
const receipt = local('critic-paid-replay.json');
const key = (await readFile(local('../../.runtime-secrets/taotoken-evolution-20261123.key'), 'utf8')).trim();
const report = {source_sha256: createHash('sha256').update(await readFile(local('../src/public-contract.mjs'))).digest('hex'), model:'deepseek-flash', calls:[]};
await writeFile(receipt, JSON.stringify(report), {flag:'wx'});
for (const {task,payload} of fixture) {
  const catalog = requirementCatalog(payload.original_task, {includeProse:true});
  assert.ok(catalog.length);
  const call = {task, state:'in_flight', catalog_ids:catalog.map(r => r.id)};
  report.calls.push(call);
  const save = () => writeFile(receipt, JSON.stringify(report,null,2));
  await save();
  try {
    const response = await fetch('https://api.taotoken.net/token/v1/messages', {
      method:'POST', headers:{'content-type':'application/json','x-api-key':key,'anthropic-version':'2023-06-01'},
      body:JSON.stringify({model:report.model,temperature:0,thinking:{type:'disabled'},max_tokens:4096,
        system:CRITIC_V4,messages:[{role:'user',content:JSON.stringify({...payload, requirement_catalog:catalog})}]}),
      signal:AbortSignal.timeout(90000)
    });
    assert.ok(response.ok, 'HTTP ' + response.status);
    const answer = await response.json();
    call.usage = answer.usage;
    call.output = answer.content.filter(block => block.type==='text').map(block => block.text).join('');
    call.state = 'responded';
    const plan = normalizeCritic(parseRoleOutput(call.output), catalog);
    call.refs_valid = true;
    call.preflight = preflightChecks(plan,{publicTask:payload.original_task,existingGaps:payload.existing_gaps,
      evidence:Object.fromEntries(payload.exact_commands.map(r => [r.id,r]))});
  } catch (error) {
    call.error = error.message;
    if (call.state==='in_flight') call.state='unknown';
  }
  await save();
  console.log(JSON.stringify({task,state:call.state,refs_valid:call.refs_valid,preflight:call.preflight,error:call.error}));
}
