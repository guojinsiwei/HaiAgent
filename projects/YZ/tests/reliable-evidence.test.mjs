import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {validObservation,selectedEvidence} from '../src/evidence-router.mjs';
import {createHash} from 'node:crypto';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
function setup(goals=[{id:'G1',quote:'order',predicate:'cancelled order',evidence_requirement:'order header',temporal_scope:'historical_event'},
 {id:'G2',quote:'cart',predicate:'item in cart',evidence_requirement:'cart contents',temporal_scope:'final_state'}]) {
 const c=new SUZController({taskId:'fixture',instruction:'Read order and cart and return answer',reliableEvidence:true,
  plannerContract:true,hldCritic:true,activeVerification:true,adaptiveRecovery:true});
 c.observe({base64:png});c.context('planner','contract');c.apply('planner',{obligations:goals},'contract');return c;
}
function act(c,command='pyautogui.click(1,1)',readOnly=false,inspection=true,keyframes=[]) {
 c.propose({actions:[command],description:'Subjective success must never leak',readOnly,inspectionAction:inspection});
 c.observe({base64:png,receipt:{status:'unknown',publicMessage:'CLAIM_OF_SUCCESS'},keyframes});
}
function plan(c) {c.context('critic','verify');c.apply('critic',{checks:[{goal_ids:c.state.obligations.map(g=>g.id),instruction:'Inspect the raw evidence for each requirement',expected:'original requirements visibly met'}]},'verify');c.context('critic','verdict');}
function verdict(c,assessments) {
 return {decision:'accept',task_audit:{decision:'supported',target:'fixture',requested_effect:c.instruction,observed_effect:'fixture images',
  equivalent:true,unverified:[],frame_ids:[c.state.current],reason:'independent comparison'},
  assessments:[{id:'G0',status:'met',basis:'goal_coverage',frame_ids:[c.state.current],reason:'all original conditions covered'},...assessments]};
}
function met(id,frame,evidence,basis='visible_result') {return {id,status:'met',basis,frame_ids:[frame],evidence_ids:[evidence],check_ids:['K1_1'],reason:'raw fixture evidence'};}

test('click then delayed WAIT result reaches verdict without an artificial click (635)',()=>{
 const c=setup([{id:'G1',quote:'cart',predicate:'item in cart',evidence_requirement:'cart',temporal_scope:'final_state'}]);
 act(c);act(c,'WAIT',true,false);assert.equal(c.state.evidence.E2.observation_origin,'E1');
 plan(c);assert.ok(c.verification.state.checks[0].evidence_ids.includes('E2'));
 c.apply('critic',verdict(c,[met('G1','F2','E2')]),'verdict');assert.equal(c.propose({actions:['DONE']}).allowed,true);
});
test('WAIT alone, failed origin and forged IDs cannot become successful evidence',()=>{
 const c=setup();act(c,'WAIT',true,false);assert.equal(validObservation(c.state,'E1'),false);
 act(c);c.state.transitions.at(-1).receipt.status='failure';act(c,'WAIT',true,false);
 assert.equal(validObservation(c.state,'E3'),false);assert.equal(validObservation(c.state,'E999'),false);
});
test('several waits retain the originating action and do not manufacture new writes',()=>{
 const c=setup();act(c);for(let i=0;i<5;i++)act(c,'WAIT',true,false);
 assert.equal(c.state.evidence.E6.observation_origin,'E1');assert.equal(validObservation(c.state,'E6'),true);
 assert.equal(c.state.lastPotentialWriteStep,1);
});
test('ordinary archived order F frame and current cart frame jointly close 439',()=>{
 const c=setup();act(c);act(c);c.state.requestedEvidence=['F1'];plan(c);
 c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event'),met('G2','F2','E2')]),'verdict');
 assert.equal(c.state.review.accepted,true);assert.deepEqual(c.state.goalEvidence.G1.frame_ids,['F1']);
});
test('old final-state proof is invalid after a possibly mutating action',()=>{
 const c=setup();act(c);act(c);plan(c);
 assert.throws(()=>c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event'),met('G2','F1','E1')]),'verdict'),/fresh/);
 assert.equal(c.state.review,null);
});
test('scrolling preserves final-state proof but still requires explicit per-goal review',()=>{
 const c=setup();act(c);act(c,'pyautogui.scroll(-3)',true,true);plan(c);
 c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event'),met('G2','F1','E1')]),'verdict');
 assert.equal(c.state.review.accepted,true);
});
test('a real transient screenshot is archived, retrieved and bound to its executed action',()=>{
 const c=setup();const hash=createHash('sha256').update(Buffer.from(png,'base64')).digest('hex');
 act(c,'pyautogui.click(1,1)',false,true,[{base64:png,source_sha256:hash,offset_seconds:.4,ocr_text:'order cancelled'}]);
 assert.equal(c.state.transientFrames[0].evidence_id,'E1');assert.ok(selectedEvidence(c.state,c.semantic.state).includes('T1_0'));
 act(c);plan(c);c.apply('critic',verdict(c,[met('G1','T1_0','E1','historical_event'),met('G2','F2','E2')]),'verdict');
 assert.equal(c.state.review.accepted,true);
});
test('wrong screenshot-to-action binding is rejected even when both IDs exist',()=>{
 const c=setup();act(c);act(c);plan(c);
 assert.throws(()=>c.apply('critic',verdict(c,[met('G1','F0','E2','historical_event'),met('G2','F2','E2')]),'verdict'));
});
test('explicit retrieval returns original archived images with zero GUI actions',()=>{
 const c=setup();act(c);for(let i=0;i<8;i++)act(c,'pyautogui.scroll(1)',true,true);plan(c);
 const count=c.state.transitions.length;
 c.apply('critic',{decision:'retrieve',frame_ids:['F1'],reason:'need original order header'},'verdict');
 const ctx=c.context('critic','verdict');assert.ok(ctx.images.some(f=>f.id==='F1'));assert.equal(c.state.transitions.length,count);
 assert.throws(()=>c.apply('critic',{decision:'retrieve',frame_ids:['F1'],reason:'again'},'verdict'),/already supplied/);
 assert.throws(()=>c.apply('critic',{decision:'retrieve',frame_ids:['F999'],reason:'foreign'},'verdict'),/unknown/);
});
test('partial verified goals persist through revision, without auto accepting the other goals',()=>{
 const c=setup();act(c);act(c);plan(c);
 const v=verdict(c,[met('G1','F1','E1','historical_event'),{...met('G2','F2','E2'),status:'unknown',basis:'insufficient',next_step:'inspect cart'}]);
 v.decision='insufficient';v.assessments[0]={...v.assessments[0],status:'unknown',next_step:'inspect cart'};
 v.task_audit={...v.task_audit,decision:'inspect',unverified:['cart'],next_step:'inspect cart'};
 c.apply('critic',v,'verdict');assert.ok(c.state.goalEvidence.G1);assert.equal(c.state.goalEvidence.G2,undefined);
 assert.equal(c.propose({actions:['DONE']}).allowed,false);assert.equal(c.schedule().plan,true);
});
test('candidate answer is separate from optimistic Solver prose and is revision-bound (14/188)',()=>{
 const c=setup([{id:'G1',quote:'answer',predicate:'return count',evidence_requirement:'count screenshot',temporal_scope:'final_state',evidence_type:'answer'}]);
 act(c);c.completionCandidate('TRUST_ME_ALL_DONE');c.proposedAnswer({task_type:'RETRIEVE',status:'SUCCESS',retrieved_data:[0],extra:'TRUST_ME_ALL_DONE'});plan(c);
 const ctx=c.context('critic','verdict');assert.equal(JSON.stringify(ctx.payload).includes('TRUST_ME_ALL_DONE'),false);
 assert.equal(JSON.stringify(ctx.payload).includes('CLAIM_OF_SUCCESS'),false);assert.deepEqual(ctx.payload.proposed_answer.retrieved_data,[0]);
 const a={...met('G1','F1','E1','answer'),answer_revision:ctx.payload.answer_revision};
 c.apply('critic',verdict(c,[a]),'verdict');assert.equal(c.propose({actions:['DONE']}).allowed,true);
 c.proposedAnswer({task_type:'RETRIEVE',status:'SUCCESS',retrieved_data:[99]});assert.equal(c.propose({actions:['DONE']}).allowed,false);
 c.context('critic','verdict');assert.throws(()=>c.apply('critic',verdict(c,[a]),'verdict'),/stale/);
});
test('candidate answer alone and an absent or failed answer never authorize completion',()=>{
 const c=setup([{id:'G1',quote:'answer',predicate:'return count',evidence_requirement:'count screenshot',temporal_scope:'final_state',evidence_type:'answer'}]);
 act(c);plan(c);const a={...met('G1','F1','E1','answer'),answer_revision:0};
 assert.throws(()=>c.apply('critic',verdict(c,[a]),'verdict'),/absent/);
 c.proposedAnswer({task_type:'RETRIEVE',status:'UNKNOWN_ERROR',retrieved_data:[0]});c.context('critic','verdict');
 assert.throws(()=>c.apply('critic',verdict(c,[{...a,answer_revision:1}]),'verdict'),/unsuccessful/);
});
test('global coverage cannot hide an unknown goal or omitted goal',()=>{
 const c=setup();act(c);plan(c);
 assert.throws(()=>c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event')]),'verdict'),/coverage/);
});

test('late archived retrieval supplies eligible E references and completes without redoing actions',()=>{
 const c=setup();act(c);for(let i=0;i<9;i++)act(c,'pyautogui.scroll(1)',true,true);plan(c);
 assert.equal(c.verification.state.checks[0].evidence_ids.includes('E1'),false);
 const count=c.state.transitions.length;
 c.apply('critic',{decision:'retrieve',frame_ids:['F1'],reason:'read old order details'},'verdict');
 c.context('critic','verdict');assert.ok(c.verification.state.checks[0].evidence_ids.includes('E1'));
 c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event'),met('G2',c.state.current,'E10')]),'verdict');
 assert.equal(c.propose({actions:['DONE']}).allowed,true);assert.equal(c.state.transitions.length,count);
});

test('corrupt transient samples leave the complete previous state and pending action unchanged',()=>{
 const c=setup();c.propose({actions:['WAIT'],description:'wait',readOnly:true});const before=c.snapshot();
 assert.throws(()=>c.observe({base64:png,keyframes:[{base64:png,source_sha256:'0'.repeat(64),offset_seconds:.4}]}),/hash mismatch/);
 assert.deepEqual(c.snapshot(),before);
 assert.throws(()=>c.observe({base64:'not-an-image'}),/header/);assert.deepEqual(c.snapshot(),before);
});

test('changing a proposed answer invalidates an already supplied Critic context',()=>{
 const c=setup();act(c);plan(c);
 c.proposedAnswer({task_type:'RETRIEVE',status:'SUCCESS',retrieved_data:[99]});
 assert.throws(()=>c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event'),met('G2','F1','E1')]),'verdict'),/context is stale/);
 assert.equal(c.state.review,null);
});

test('restored task-local archive retains goal bindings and requires a new explicit verdict',()=>{
 const c=setup();act(c);act(c);plan(c);
 c.apply('critic',verdict(c,[met('G1','F1','E1','historical_event'),met('G2','F2','E2')]),'verdict');
 act(c,'pyautogui.scroll(-3)',true,true);
 const saved=c.snapshot();const rows=c.visual.forRole({taskId:c.taskId,role:'critic',currentFrameId:c.state.current,
  extraFrameIds:c.state.frames.map(f=>f.id)}).frames.map(f=>({...f,base64:f.dataUrl.split(',')[1]}));
 const restored=new SUZController({taskId:c.taskId,instruction:c.instruction,state:saved,reliableEvidence:true,
  plannerContract:true,hldCritic:true,activeVerification:true,adaptiveRecovery:true});
 restored.restoreFrames(rows);
 assert.deepEqual(restored.state.goalEvidence.G1.frame_ids,['F1']);assert.equal(restored.propose({actions:['DONE']}).allowed,false);
 assert.ok(restored.context('critic','verdict').images.some(f=>f.id==='F1'));
 assert.throws(()=>new SUZController({taskId:'different-task',instruction:c.instruction,state:saved}),/cross-task/);
});
