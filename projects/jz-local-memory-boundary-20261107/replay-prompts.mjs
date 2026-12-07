// Offline presentation regression on actual captured request text. No model or GUI.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {projectTaskLocalPayload,localOnlyPrompt} from '../JZ/yz_source/src/task-local-boundary.mjs';
const root=new URL('./',import.meta.url);
const rows=JSON.parse(fs.readFileSync(new URL('frozen-prompts.json',root),'utf8').replace(/^\uFEFF/,''));
assert.ok(rows.length>0);
const results=[];
for(const row of rows) {
  const before=row.payload,original=JSON.stringify(before);
  const active=before.planner?.active_route??null;
  const controller={taskMemoryEnabled:false,state:{current:before.frame_id},planner:{active:()=>active}};
  const after=projectTaskLocalPayload(before,controller),system=localOnlyPrompt(row.system,row.role);
  assert.equal(JSON.stringify(before),original);
  assert.deepEqual(after.evidence,before.evidence);
  assert.deepEqual(after.visual,before.visual);
  assert.equal(after.original_task,before.original_task);
  assert.deepEqual(after.memory??[],[]);
  assert.equal(after.diagnosis,undefined);
  assert.ok((after.retained_routes??[]).every(r=>r.id===active?.id&&r.evaluation===undefined));
  for(const key of ['records','segments','retrieved_segments'])assert.equal(after.semantic_trace?.[key]?.length??0,0);
  assert.equal(after.structured_context?.analysis_and_conclusions?.length??0,0);
  assert.ok(!system.includes('memories:[{kind:'));
  assert.ok(!system.includes('retrieved_segments with the current interface'));
  results.push({episode:row.episode,frame:row.frame,role:row.role,
    old_retrieved_segments:before.semantic_trace?.retrieved_segments?.length??0,
    old_retained_routes:before.retained_routes?.length??0,
    new_retained_routes:after.retained_routes?.length??0,
    old_semantic_segments:before.semantic_trace?.segments?.length??0,
    passed:true});
}
assert.ok(results.some(x=>x.old_retrieved_segments>0),'fixture must expose historical recall');
assert.ok(results.some(x=>x.old_retained_routes>1),'fixture must expose old route pool');
const report={mode:'offline_request_projection',model_calls:0,gui_actions:0,requests:rows.length,results};
fs.writeFileSync(new URL('prompt-regression.json',root),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report,null,2));
