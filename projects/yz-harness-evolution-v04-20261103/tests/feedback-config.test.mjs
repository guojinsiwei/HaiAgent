import {test} from 'node:test';
import assert from 'node:assert/strict';
import {summarizeSnapshot} from '../lib/feedback.mjs';
import {prepareConfig} from '../cli.mjs';
import {BASE_POLICY,policyId,validateHarnessConfig} from '../yz_source/src/harness-policy.mjs';
const version={policy:BASE_POLICY,policy_id:policyId(BASE_POLICY)};
const config={schema_version:1,mode:'enforce',...version};
const bytes=s=>Buffer.from(JSON.stringify(s));
function snapshot(){return {taskId:'task-a',harnessEvolution:structuredClone(config),
 evidence:{E1:{executed:true,complete:true,receipt_status:'unknown'}},
 events:[{type:'role_applied',role:'monitor',step:1},
 {type:'harness_evolution_feedback',step:1,evidence_id:'E1',policy_id:config.policy_id,outcome:'ineffective',memory_failure:true},
 {type:'structured_context_supplied',role:'solver',step:1,frame_id:'F1',management:{omitted:{facts:2}}}]};}

test('summary aggregates signals without exporting local IDs or content; repeated evidence counts once',()=>{
 const s=snapshot();s.memory={items:[{id:'M1',conclusion:'DO NOT TRANSFER'}]};s.events.push(s.events[1],s.events[2]);
 const out=summarizeSnapshot(bytes(s));
 assert.deepEqual(out.signals,{memory_failures:1,history_pressure:1});
 assert.equal(out.provenance,'synthetic');
 assert.equal(JSON.stringify(out).includes('DO NOT TRANSFER'),false);
 assert.equal(JSON.stringify(out).includes('M1'),false);
});
test('export rejects mismatched policy, unsuccessful receipt and missing accepted Monitor',()=>{
 for(const mutate of [s=>s.harnessEvolution.policy_id='a'.repeat(64),s=>s.evidence.E1.receipt_status='failed',
 s=>s.events.shift(),s=>s.events[1].step=5,s=>s.harnessEvolution=null]) {
  const s=snapshot();mutate(s);assert.throws(()=>summarizeSnapshot(bytes(s),'production_snapshot'));
 }
});
test('configuration removes obsolete evolution, keeps model and schedule settings; off fully opts out',()=>{
 const base={structured_context:true,adaptive_recovery:true,context_evolution:{schema_version:1,mode:'enforce'},
 evolution_policy:{legacy:true},model:'original',temperature:0.4,monitor_every:3,route_window:8};
 const before=structuredClone(base),next=prepareConfig(base,version);
 assert.equal(next.harness_evolution.mode,'shadow');assert.equal(next.context_evolution,undefined);
 assert.equal(next.evolution_policy,undefined);assert.equal(next.model,'original');assert.equal(next.monitor_every,3);
 assert.deepEqual(base,before);assert.equal(prepareConfig(next,version,'off').harness_evolution,undefined);
 assert.throws(()=>prepareConfig({},version));
});
test('policy schema rejects unknown behavior and forged policy IDs',()=>{
 assert.throws(()=>validateHarnessConfig({...config,policy:{...BASE_POLICY,role:'new'}}));
 assert.throws(()=>validateHarnessConfig({...config,policy_id:'f'.repeat(64)}));
 assert.deepEqual(validateHarnessConfig(config),config);
});
