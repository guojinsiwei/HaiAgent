import assert from 'node:assert/strict';

// Independent reader for the documented wire format. Used only in verification.
export function decodePanelDelta(previous,delta) {
  assert.ok(previous,'missing full panel before delta');
  const next={...previous,...delta.replace};
  for(const field of delta.remove)delete next[field];
  if(delta.route_progress) {
    assert.ok(!Object.hasOwn(delta.replace,'semantic_planner')&&!delta.remove.includes('semantic_planner'));
    const {id,executions}=delta.route_progress;
    const planner=previous.semantic_planner;
    assert.deepEqual(Object.keys(delta.route_progress).sort(),['abandon_when','executions','id','progress_signal']);
    assert.equal(planner?.active_route?.id,id,'missing or different route anchor');
    assert.deepEqual(planner.active_route.progress_signal,delta.route_progress.progress_signal);
    assert.deepEqual(planner.active_route.abandon_when,delta.route_progress.abandon_when);
    assert.ok(Number.isSafeInteger(executions)&&executions>=0,'invalid route counter');
    next.semantic_planner={...planner,active_route:{...planner.active_route,executions}};
  }
  if(delta.evidence_window) {
    assert.ok(!Object.hasOwn(delta.replace,'evidence')&&!delta.remove.includes('evidence'));
    const {keep,append}=delta.evidence_window;
    const byId=new Map(previous.evidence.map(row=>[row.id,row]));
    assert.equal(byId.size,previous.evidence.length);
    next.evidence=[...keep.map(id=>{
      assert.ok(byId.has(id),'missing retained evidence '+id);
      return byId.get(id);
    }),...append];
    assert.equal(new Set(next.evidence.map(row=>row.id)).size,next.evidence.length);
  }
  return next;
}
