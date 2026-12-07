import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {configId} from '../src/collaboration-experience.mjs';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const g={schema_version:1,hook:'agent_main',entry:'verdict',max_steps:96,max_role_calls:16,max_solver_calls:4,max_model_requests:32,nodes:[
 {id:'verdict',type:'role',role:'critic',stage:'verdict',on_success:'solver',on_failure:'solver'},
 {id:'solver',type:'solver',on_action:'dispatch',on_done:'capture',on_fail:'solver',on_error:'solver'},
 {id:'dispatch',type:'dispatch',on_success:'yield',on_failure:'solver'},
 {id:'yield',type:'yield',next:'verdict'},
 {id:'capture',type:'capture_completion',on_success:'finish',on_failure:'solver'},
 {id:'finish',type:'finalize',mode:'success',on_success:'end',on_failure:'solver'},
 {id:'end',type:'end'}]};
function setup(){
 const c=new SUZController({taskId:'receipt',instruction:'Inspect report',structuredContext:true,hldCritic:true,reliableEvidence:true,activeVerification:true,adaptiveRecovery:true,
  collaborationEvolution:{schema_version:1,mode:'enforce',version_id:configId([],null,g),experiences:[],workflow:g}});
 c.observe({base64:png});c.context('critic','plan');c.apply('critic',{obligations:[{id:'G1',quote:'report',predicate:'report inspected'}]},'plan');
 for(let i=0;i<2;i++){c.propose({actions:['pyautogui.click(1,1)'],description:'Inspect',inspectionAction:true});c.observe({base64:png,receipt:{status:'unknown'}});}
 c.context('critic','verify');c.apply('critic',{checks:[{goal_ids:['G0','G1'],instruction:'Inspect report',expected:'report visible'}]},'verify');
 const run=c.mainStart(),op=c.mainNext({run_id:run.run_id,frame_id:run.frame_id});assert.equal(op.operation.stage,'verdict');
 c.context('critic','verdict');c.state.supplied.critic.frame_ids=c.state.supplied.critic.frame_ids.filter(x=>x!=='F0');
 return {c,op};
}
test('native archived-frame request is an accepted Graph operation without accepting completion',()=>{
 const {c,op}=setup();c.apply('critic',{decision:'retrieve',frame_ids:['F0'],reason:'Need earlier visible evidence'},'verdict');
 const reply=c.mainRecord({run_id:op.run_id,frame_id:op.frame_id,token:op.token,outcome:'success'});
 assert.notEqual(reply.status,'aborted');assert.deepEqual(c.state.requestedEvidence,['F0']);
 assert.notEqual(c.verification.state.phase,'verified');assert.equal(c.state.halted,null);
 assert.ok(c.context('critic','verdict').images.some(x=>x.id==='F0'));
});
test('host cannot claim success without a real native acceptance or retrieval receipt',()=>{
 const {c,op}=setup();const reply=c.mainRecord({run_id:op.run_id,frame_id:op.frame_id,token:op.token,outcome:'success'});
 assert.equal(reply.status,'aborted');assert.match(reply.reason,/native acceptance/);
});
test('invalid frame retrieval remains rejected',()=>{
 const {c}=setup();assert.throws(()=>c.apply('critic',{decision:'retrieve',frame_ids:['F999'],reason:'invalid'},'verdict'),/unknown archived/);
});
