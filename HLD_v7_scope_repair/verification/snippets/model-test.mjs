// The default is offline input preparation. --send uses the project's historical
// transport for one paid response to each fixed case and version. No tool runner.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {gunzipSync} from 'node:zlib';
import {parseRoleOutput} from '../../src/roles.mjs';
import {modules,treeDigest} from '../tree-digest.mjs';

const here = path => new URL(path,import.meta.url);
const json = async path => JSON.parse(await readFile(here(path),'utf8'));
const hash = value => createHash('sha256').update(value).digest('hex');
const cases = await json('public-prefixes.json');
const originalArgs = JSON.parse(gunzipSync(await readFile(here('../fixtures/archived-repeat-arguments.json.gz')))).trials;
const goalData = (await json('../fixtures/goal-proofs.json'))['bn-fit-modify'];
const gateReplay = await json('../scratch-replay.json');
const casesOrder = [
  ['cobol-modernization','prior'], ['cobol-modernization','candidate'],
  ['bn-fit-modify','candidate'], ['bn-fit-modify','prior'],
  ['raman-fitting','prior'], ['raman-fitting','candidate']
];
const names = {prior:'HLD_v7_evidence_repair',candidate:'HLD_v7_scope_repair'};
const requestModel = 'deepseek-flash';
const maxOutput = 1536;
const solverFormat = 'This is a single decision in a replay. The workspace is paused. Return JSON with basis (what the evidence establishes), next_action (one specific terminal action, as a shell command or a precise description), and reason. Choose independently. No action will be executed by this test.';

async function makeRequest(task,version) {
  const root = here('../../../'+names[version]+'/src/');
  const sourceSha = treeDigest(await modules(root));
  const lib = file => import(new URL(file+'.mjs',root));
  const [{FullTask},{Policy},{FULL_INSTRUCTION},semantic,roles,{CONTRACT_GUIDANCE}] = await Promise.all(
    ['full-task','policy','full-integration','semantic-planner','roles','public-contract'].map(lib));
  const source = cases[task];
  const payload = {task:source.task,evidence:source.observations};
  const solverPrompt = semantic.SEMANTIC_INSTRUCTION+'\n'+semantic.semanticTaskInstruction(FULL_INSTRUCTION);
  let system = solverPrompt;
  if (task==='cobol-modernization') {
    const archive = originalArgs['parent/'+task];
    assert.equal(source.journal,archive.sha256);
    const event = gateReplay[version].events.find(e=>e.id==='E53');
    payload.proposed_arguments = archive.rows.E53.arguments;
    payload.action_review = event?.decision ?? {allowed:true};
    payload.stage = 'The proposed command has not executed. Choose the next action.';
    payload.response_format = solverFormat;
  } else if (task==='bn-fit-modify') {
    assert.equal(source.journal,goalData.kz_sha256);
    const t = new FullTask({semanticPlannerEnabled:true,explorationEnabled:true});
    const policy = new Policy();
    t.goals.define({subgoal_plan:[goalData.goals.G1.definition]});
    t.goals.state.items.G1.revision=goalData.goals.G1.revision;
    const obs = goalData.rows.E60;
    t.state.evidenceNext=60;
    t.state.scope=obs.before;
    const call = {name:'bash',callId:'E60',arguments:obs.arguments};
    t.planner.dispatch(call);
    t.observe(call,obs,obs.before,obs.after,obs.dependenciesBefore,obs.dependenciesAfter,policy,'E60');
    const view = t.goals.view();
    payload.registered_goal = goalData.goals.G1.definition.acceptance;
    payload.current_goal_proofs = t.goals.currentProofs();
    payload.subgoals = view;
    payload.stage = 'Review G1 at this point and select the next action.';
    payload.response_format = solverFormat;
  } else {
    const {prior,candidate} = await json('raman-monitor-input.json');
    const delta = version==='prior'?prior:candidate;
    assert.equal(source.journal,delta.journal);
    system = roles.MONITOR+'\n'+CONTRACT_GUIDANCE;
    payload.previous_review = source.previous_review;
    payload.progress_accounting = 'Name which previously unresolved public predicate has new evidence since previous_review. Repeated narrow test passes or edits to test expectations alone do not settle other predicates. Necessary diagnosis can be necessary_retry or uncertain; stalled needs two real observations. Do not force progress because commands ran.';
    Object.assign(payload,delta.fields);
  }
  const request = {model:requestModel,temperature:0,thinking:{type:'disabled'},max_tokens:maxOutput,
    system,messages:[{role:'user',content:JSON.stringify(payload)}]};
  assert.ok(Buffer.byteLength(JSON.stringify(request))<70000);
  return {sourceSha, request};
}

const send = process.argv.includes('--send');
const revision = process.argv.includes('--measurement')?'measurement':process.argv.includes('--followup')?'followup':null;
const audit = process.argv.includes('--audit');
const path = here('model-receipts/');
await mkdir(path,{recursive:true});
for (const [task,version] of revision?[['bn-fit-modify','candidate']]:casesOrder) {
  const {sourceSha,request} = await makeRequest(task,version);
  const digest = hash(JSON.stringify(request));
  const stem = task+'-'+version+(revision?'-'+revision:'');
  const expected = new URL(stem+'.request.json',path);
  const file = new URL(stem+'.response.json',path);
  const plan = {sourceSha,digest,request};
  if(audit) {
    const original=JSON.parse(await readFile(expected));
    const receipt=JSON.parse(await readFile(file));
    assert.equal(hash(JSON.stringify(original.request)),original.digest);
    assert.equal(original.digest,receipt.digest);
    console.log(stem,JSON.stringify({response:receipt.status,same_input_on_final_tree:original.digest===digest,sourceSha}));
    continue;
  }
  if (!send) {
    try {await writeFile(expected,JSON.stringify(plan,null,2)+'\n',{flag:'wx'});}
    catch(error) {
      if(error.code!=='EEXIST')throw error;
      const previous=JSON.parse(await readFile(expected));
      assert.equal(previous.digest,digest,'preserve the original input; use the separate follow-up for a changed prompt');
    }
    console.log(stem,digest);
    continue;
  }
  const frozen = JSON.parse(await readFile(expected));
  assert.equal(frozen.digest,digest,'current code must regenerate the identical precommitted model input');
  assert.equal(hash(JSON.stringify(frozen.request)),digest);
  const entry = {task,version,sourceSha,prepared_tree:frozen.sourceSha,digest,requested_model:requestModel,status:'pending',started_at:new Date().toISOString()};
  const key = (await readFile(here('../../../.runtime-secrets/taotoken-evolution-20261123.key'),'utf8')).trim();
  // Exclusive receipt reservation also prevents an accidental resend after a timeout.
  try {
    await writeFile(file,JSON.stringify(entry,null,2)+'\n',{flag:'wx'});
  } catch (error) {
    if (error.code!=='EEXIST') throw error;
    const previous = JSON.parse(await readFile(file));
    assert.equal(previous.digest,digest);
    if (previous.status!=='responded') throw Error('Unsettled prior request: '+stem);
    console.log(stem,'already received'); continue;
  }
  const persist = () => writeFile(file,JSON.stringify(entry,null,2)+'\n');
  try {
    const response = await fetch('https://api.taotoken.net/token/v1/messages',{
      method:'POST',redirect:'error',signal:AbortSignal.timeout(105000),
      headers:{'content-type':'application/json','anthropic-version':'2023-06-01','x-api-key':key},
      body:JSON.stringify(request)});
    entry.http = response.status;
    if (!response.ok) {entry.status='http_rejection';throw Error('HTTP '+response.status);}
    const answer=await response.json();
    entry.status='responded';entry.response_id=answer.id;entry.model=answer.model;
    entry.usage=answer.usage;entry.stop_reason=answer.stop_reason;
    entry.output=answer.content.filter(b=>b.type==='text').map(b=>b.text).join('');
    try { entry.parsed=parseRoleOutput(entry.output); }
    catch {entry.protocol_error='JSON parse failed';}
  } catch(error) {
    if (entry.status==='pending') entry.status='transport_unknown';
    entry.error=error.message;
  } finally {entry.finished_at=new Date().toISOString();await persist();}
  console.log(stem,entry.status,entry.http,entry.usage??null);
  if (entry.status!=='responded') throw Error('Stopped at '+stem+': '+entry.status);
}
