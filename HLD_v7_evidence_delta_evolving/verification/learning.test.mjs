import test from 'node:test';
import assert from 'node:assert/strict';
import {createPolicy,extractEpisodes,proposePolicy,selectRouteHint} from '../src/route-evolution.mjs';

function receipt(n,route,status='unknown') {
  const id = 'E'+n, callId = 'call-'+n;
  return [{event:'semantic_route_action',callId,route_id:route},
    {event:'outcome',callId,evidence:{id,callId,executed:true,complete:true,checkStatus:status}},
    {event:'semantic_route_observation',route_id:route,evidence_id:id,complete:true,check_status:status}];
}
function recovered(axis='mechanism') {
  return [...receipt(1,'D1'),...receipt(2,'D1'),{event:'semantic_route_switched',
    from:'D1',to:'D2',source:'planner',trigger:{kind:'monitor_stalled',evidence_ids:['E1','E2']},
    contrast:{dimension:axis}}, ...receipt(3,'D2','public_check_passed')];
}
const run = taskId => ({taskId,events:recovered(),reward:1});

test('two independent recovered routes create one rule; repeated attempts and incomplete receipts cannot', () => {
  const p = proposePolicy([run('a'),run('b')]);
  assert.deepEqual(p.rules,[{trigger:'monitor_stalled',axis:'mechanism'}]);
  assert.deepEqual(proposePolicy([run('a')]).rules,[]);
  assert.throws(()=>proposePolicy([run('a'),run('a')]),/Duplicate/);
  assert.deepEqual(proposePolicy([run('a'),{...run('b'),reward:0}]).rules,[]);
  const broken = recovered();
  broken.at(-2).evidence.callId='unrelated';
  assert.deepEqual(extractEpisodes(broken),[]);
});

test('rule needs distinct complete receipts on the current route; prior generations keep their exclusions', () => {
  const p = proposePolicy([run('a'),run('b')]);
  const active = createPolicy({...p,stage:'active'});
  assert.throws(()=>proposePolicy([run('a')],active),/previously/);
  const next = proposePolicy([run('c')],active);
  assert.equal(next.parentId,active.id);
  assert.deepEqual(next.rules,active.rules);
  const state = {trigger:{kind:'monitor_stalled',evidence_ids:['E1','E2']},
    evidence:{E1:{complete:true,executed:true,semanticRoute:'D1'},E2:{complete:true,executed:true,semanticRoute:'D2'}},
    routes:[{status:'active',id:'D1'}]};
  assert.equal(selectRouteHint(next,state),null);
  state.evidence.E2.semanticRoute = 'D1';
  assert.equal(selectRouteHint(next,state).preferred_axis,'mechanism');
  state.trigger.evidence_ids=['E1','E1'];
  assert.equal(selectRouteHint(next,state),null);
});
