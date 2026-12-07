import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {SUZController} from '../src/controller.mjs';
import {retrieveTransient} from '../src/critic-evidence.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const sha=createHash('sha256').update(Buffer.from(png,'base64')).digest('hex');
function setup(){const c=new SUZController({taskId:'new',instruction:'Send report then keep inbox open',
  hldCritic:true,adaptiveRecovery:true,activeVerification:true,plannerContract:true});
  c.observe({base64:png});c.context('planner','contract');c.apply('planner',{obligations:[
    {id:'G1',quote:'Send report',predicate:'report sent',evidence_requirement:'send confirmation',temporal_scope:'historical_event'},
    {id:'G2',quote:'keep inbox open',predicate:'inbox visible',evidence_requirement:'current inbox',temporal_scope:'final_state'}]},'contract');return c;}
test('Planner owns immutable versioned checklist; Critic cannot replace it',()=>{
 const c=setup();assert.equal(c.state.contractVersion.author,'planner');
 c.context('critic','plan');assert.throws(()=>c.apply('critic',{obligations:[]},'plan'),/belongs/);
 c.context('planner','contract');assert.throws(()=>c.apply('planner',{obligations:[]},'contract'),/immutable/);
 assert.equal(c.state.obligations[0].quote,c.instruction);
});
test('all Critic stages exclude recursive subjective contamination and preserve actual typed text',()=>{
 const c=setup();c.propose({actions:['pyautogui.write("report complete") # SENTINEL'],
  objectiveCommand:'pyautogui.write("report complete")',description:'SENTINEL',inspectionAction:true});
 c.observe({base64:png,receipt:{status:'unknown',publicMessage:'SENTINEL'}});
 c.state.completionCandidate={summary:'SENTINEL'};c.state.routeFeedback=[{reason:'SENTINEL'}];
 c.state.recoveryItems=[{status:'pending',reason:'SENTINEL'}];c.state.goalIssues={G1:{reason:'SENTINEL'}};
 c.state.review={accepted:true,reason:'SENTINEL'};
 for(const stage of ['verify','check','audit','review','verdict']){
  const ctx=c.context('critic',stage),serialized=JSON.stringify(ctx);
  assert.ok(!serialized.includes('SENTINEL'),stage);assert.ok(serialized.includes('report complete'));
 }
});
test('transient screenshot retrieved after later actions and linked to its real E action',()=>{
 const c=setup();c.propose({actions:['pyautogui.click(1,1)'],inspectionAction:true});
 c.observe({base64:png,keyframes:[{base64:png,source_sha256:sha,offset_seconds:.4,ocr_text:'report sent confirmation'}]});
 for(let i=0;i<5;i++){c.propose({actions:['pyautogui.click(2,2)'],inspectionAction:true});c.observe({base64:png});}
 const ctx=c.context('critic','verify');assert.ok(ctx.images.some(f=>f.id==='T1_0'));
 assert.equal(ctx.payload.transient_keyframes[0].evidence_id,'E1');assert.ok(ctx.payload.evidence.E1);
 c.apply('critic',{checks:[{goal_ids:['G0','G1','G2'],instruction:'inspect sent confirmation and current inbox',expected:'report sent/inbox open'}]},'verify');
 c.context('critic','verdict');
 const answer={decision:'accept',task_audit:{decision:'supported',target:'inbox',requested_effect:c.instruction,
  observed_effect:'fixture',equivalent:true,unverified:[],frame_ids:['F6'],reason:'fixture'},
  assessments:c.state.obligations.map(o=>({id:o.id,status:'met',basis:o.id==='G1'?'historical_event':'visible_result',
   frame_ids:o.id==='G1'?['T1_0']:['F6'],check_ids:['K1_1'],evidence_ids:o.id==='G1'?['E1']:['E6'],reason:'fixture'}))};
 c.apply('critic',answer,'verdict');assert.equal(c.state.review.accepted,true);
 answer.assessments[2].basis='historical_event';answer.assessments[2].frame_ids=['T1_0'];
 c.verification.state.phase='verifying';assert.throws(()=>c.apply('critic',answer,'verdict'),/current/);
});
test('retrieval ranks keyword matches and respects explicit image budget',()=>{
 const rows=Array.from({length:100},(_,i)=>({id:'T'+i,step:i,ocr_text:i===0?'report sent':'unrelated',evidence_id:'E'+i,offset_seconds:.1}));
 assert.deepEqual(retrieveTransient(rows,'report sent',[],3).map(r=>r.id),['T0']);
});
