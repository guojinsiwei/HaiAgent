import test from 'node:test';import assert from 'node:assert/strict';
import {prepare} from '../cli.mjs';
const base={structured_context:true,adaptive_recovery:true,solver_model:'original',role_model:'original',reasoning_effort:null,budget_cny:3,benchmark:'osworld',temperature:0};
test('new config withdraws scheduling overlay and preserves model, budget and original flags',()=>{
 const old={...base,evolution_policy:{schema_version:2},evolution_mode:'enforce',capture_evolution_cuts:true};
 const c=prepare(old);for(const [k,v] of Object.entries(base))assert.deepEqual(c[k],v);
 assert.equal(c.evolution_policy,undefined);assert.equal(c.evolution_mode,undefined);assert.equal(c.capture_evolution_cuts,undefined);
 assert.deepEqual(c.context_evolution,{schema_version:1,mode:'shadow',min_samples:2});assert.equal(old.evolution_mode,'enforce');
 assert.deepEqual(prepare(c,'off'),base);
});
test('unsupported prerequisites and unknown modes fail explicitly',()=>{
 assert.throws(()=>prepare({...base,structured_context:false}));assert.throws(()=>prepare({...base,adaptive_recovery:false}));assert.throws(()=>prepare(base,'auto'));
});
