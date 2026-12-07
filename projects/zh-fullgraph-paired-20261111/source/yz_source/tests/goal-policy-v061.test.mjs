import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
function setup(){const c=new SUZController({taskId:'unseen-fixture',instruction:'Open the account settings. I may change my profile later.',goalPolicyV061:true,plannerContract:true});c.observe({base64});return c;}
test('unreviewed FAIL cannot bypass termination review; irreducible review expires on new observation',()=>{
 const c=setup();assert.equal(c.propose({actions:['FAIL']}).allowed,false);
 c.context('critic','audit');
 const r={decision:'fail',goal_status:'unmet',blocker_type:'irreducible',reason:'fixture visible blocker',next_step:'report blocker',frame_ids:['F0'],evidence_ids:[]};
 assert.throws(()=>c.failureReview({...r,frame_ids:['F999']}),/current screenshot/);
 assert.throws(()=>c.failureReview({...r,blocker_type:'uncertain'}),/irreducible/);
 c.failureReview({...r,decision:'complete',goal_status:'met',blocker_type:'none'});
 assert.equal(c.propose({actions:['FAIL']}).allowed,false);
 c.failureReview(r);assert.equal(c.propose({actions:['FAIL']}).allowed,true);
 c.observe({base64});assert.equal(c.propose({actions:['FAIL']}).allowed,false);
});
test('goal contract cannot freeze before Critic review; motivation stays out of reviewed fixture',()=>{
 const c=setup();c.context('planner','contract');
 const value={obligations:[{id:'G1',quote:'Open the account settings',predicate:'Account settings page open',evidence_requirement:'Visible page identity',temporal_scope:'final_state',evidence_type:'visual'}]};
 assert.throws(()=>c.apply('planner',value,'contract'),/Critic entailment review/);
 c.apply('planner',{...value,contract_review:{reviewer:'critic',version:'0.6.1',frame_id:'F0',decision:'revise',reason:'Later motivation does not request changing profile'}},'contract');
 assert.equal(c.state.obligations.length,2);assert.equal(c.state.contractVersion.version,2);
 assert.equal(c.state.methodVersion,'0.6.1');
 assert.match(c.context('solver').system,/motivation/);
});
